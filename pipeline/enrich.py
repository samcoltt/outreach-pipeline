"""Find each contact's own campaign site with Brave Search, then read any email published on it.

Never guesses an address: an email is stored only if it appears on a public page, and that page's
URL goes in contacts.email_source. Sets has_good_website: true = has its own campaign site,
false = searched and found none (Facebook-only counts as none). Skips Facebook entirely (its terms
forbid scraping).

Brave limit: at most 999 searches in any 31 days (MONTHLY_LIMIT, deliberately not a dashboard setting).
Each search is counted in the database *before* it's sent, so a crash can't undercount.
"""
import json
import os
import re
import time
from datetime import date, timedelta
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

from pipeline import db
from pipeline.sources import get, last_name, now

BRAVE = "https://api.search.brave.com/res/v1/web/search"
MONTHLY_LIMIT = 999  # past this Brave bills the card. Rolling 31 days, so no billing month can exceed it.
WINDOW_DAYS = 31
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
JUNK_EMAIL = re.compile(r"(example\.|sentry|wixpress|godaddy|squarespace|domain\.com|yourname|\.(png|jpe?g|gif|webp|svg)$)", re.I)
NOT_CAMPAIGN = ("facebook.com", "instagram.com", "x.com", "twitter.com", "linkedin.com", "youtube.com", "tiktok.com",
                "ballotpedia.org", "wikipedia.org", "patch.com", "dailyherald.com", "shawlocal.com", "chicagotribune.com",
                "suntimes.com", "nbcchicago.com", "wttw.com", "goodparty.org", "votesmart.org", "linktr.ee", "actblue.com",
                "winred.com", "chicagopolitics.org", "openstates.org", "pluralpolicy.com", "legistorm.com")


def letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def is_campaign_site(url: str, full_name: str) -> bool:
    """Own-domain site whose host contains the person's last name, e.g. electjanesmith.com, smith4d62.org."""
    host = urlparse(url).netloc.lower().removeprefix("www.")
    if not host or host.endswith((".gov", ".edu", ".us")) or host.endswith(NOT_CAMPAIGN):
        return False
    last = letters(last_name(full_name))
    return len(last) >= 3 and last in letters(host.rsplit(".", 1)[0])


def pick_email(emails: list[str], site: str, full_name: str) -> str | None:
    emails = [e.lower().rstrip(".") for e in emails if not JUNK_EMAIL.search(e)]
    domain, last = urlparse(site).netloc.lower().removeprefix("www."), letters(last_name(full_name))
    return (next((e for e in emails if e.endswith("@" + domain)), None)
            or next((e for e in emails if last and last in letters(e.split("@")[0])), None)
            or (emails[0] if emails else None))


def emails_on(url: str) -> list[str]:
    html = get(url).text
    soup = BeautifulSoup(html, "html.parser")
    found = [a["href"][7:].split("?")[0] for a in soup.select('a[href^="mailto:"]')]
    return found + EMAIL.findall(soup.get_text(" "))


def find_email(site: str, full_name: str) -> tuple[str | None, str | None]:
    """Homepage first, then its contact page. Returns (email, page it was on)."""
    try:
        home = get(site)
    except Exception:
        return None, None
    pages = [site]
    contact = BeautifulSoup(home.text, "html.parser").find("a", href=True, string=re.compile("contact", re.I))
    if contact:
        pages.append(urljoin(str(home.url), contact["href"]))
    for page in pages:
        try:
            email = pick_email(emails_on(page), site, full_name)
        except Exception:
            continue
        if email:
            return email, page
    return None, None


class LimitReached(Exception):
    pass


def searches_used(log: dict | None = None) -> int:
    log = json.loads(db.get_setting("brave_searches") or "{}") if log is None else log
    start = date.today() - timedelta(days=WINDOW_DAYS - 1)
    return sum(n for d, n in log.items() if date.fromisoformat(d) >= start)


def reserve_search():
    """Count one search, or raise LimitReached. Called before every Brave request."""
    log = json.loads(db.get_setting("brave_searches") or "{}")
    if searches_used(log) >= MONTHLY_LIMIT:
        raise LimitReached(f"Brave limit reached: {MONTHLY_LIMIT} searches in the last {WINDOW_DAYS} days")
    start = (date.today() - timedelta(days=WINDOW_DAYS - 1)).isoformat()
    log = {d: n for d, n in log.items() if d >= start}
    today = date.today().isoformat()
    log[today] = log.get(today, 0) + 1
    db.set_setting("brave_searches", json.dumps(log))


def search(full_name: str, jurisdiction: str, state: str, key: str) -> list[str]:
    reserve_search()
    words = re.sub(r'["“].+?["”]', "", full_name).split()
    q = f'"{words[0]} {last_name(full_name)}" {jurisdiction} {state}'
    r = httpx.get(BRAVE, params={"q": q, "count": 10}, timeout=30,
                  headers={"X-Subscription-Token": key, "Accept": "application/json"})
    r.raise_for_status()
    # Brave's own count, "per-second, per-month" remaining. If it says the month is spent, stop too.
    left = r.headers.get("X-RateLimit-Remaining", "").split(",")
    if len(left) > 1 and left[1].strip().isdigit() and int(left[1]) <= 0:
        raise LimitReached("Brave reports this month's free searches are used up")
    time.sleep(1.1)  # free plan: 1 query per second
    return [x["url"] for x in r.json().get("web", {}).get("results", [])]


def enrich(c: dict, key: str) -> tuple[dict, bool]:
    """Returns (fields to save, whether a search was spent)."""
    fields, searched = {"enriched_at": now()}, False
    site = c["website_url"] if c["website_url"] and is_campaign_site(c["website_url"], c["full_name"]) else None
    if not site:
        searched = True
        site = next((u for u in search(c["full_name"], c["jurisdiction"] or "", c["state"] or "", key)
                     if is_campaign_site(u, c["full_name"])), None)
    fields["has_good_website"] = bool(site)
    if site:
        fields["website_url"] = site
        if not c["email"]:
            email, page = find_email(site, c["full_name"])
            if email and not db.select("contacts", email=email):  # emails are unique; never steal another row's
                fields.update(email=email, email_source=page)
    return fields, searched


def run(limit: int = 100) -> str:
    key = os.environ.get("BRAVE_API_KEY")
    if not key:
        raise RuntimeError("Set BRAVE_API_KEY in .env (free plan at api-dashboard.search.brave.com)")
    run_id = db.insert("runs", {"job": "enrich", "summary": "running"})[0]["id"]
    searches = checked = sites = emails = 0
    stopped = ""
    try:
        todo = (db.client().table("contacts").select("*").is_("enriched_at", "null").neq("status", "do_not_contact")
                .order("contact_type").order("id").limit(limit * 3).execute().data)  # candidates sort first
        for c in todo:
            if searches >= limit:
                break
            try:
                fields, searched = enrich(c, key)
            except LimitReached as e:
                stopped = f" (stopped: {e})"
                break
            except httpx.HTTPStatusError as e:
                if e.response.status_code in (401, 402, 403, 429):
                    raise RuntimeError(f"Brave refused the search ({e.response.status_code}): key wrong or monthly quota used up")
                raise
            db.update("contacts", fields, id=c["id"])
            searches += searched
            checked += 1
            sites += fields["has_good_website"]
            emails += "email" in fields
        summary = f"{checked} checked, {searches} searches, {sites} campaign sites, {emails} emails found, {searches_used()}/{MONTHLY_LIMIT} Brave searches used in {WINDOW_DAYS} days{stopped}"
        db.update("runs", {"finished_at": now(), "ok": True, "summary": summary}, id=run_id)
        return summary
    except Exception as e:
        db.update("runs", {"finished_at": now(), "ok": False, "summary": repr(e)[:500]}, id=run_id)
        raise
