"""Website check: does each candidate already have their own campaign site? (Brave Search)

OFF since 2026-11-29 (website_check_enabled = false): its matches were unreliable (namesakes'
businesses, obituaries). The code is kept for later; nothing in the queue depends on it.

    python -m pipeline enrich --limit 30

Searched, in this order, only when the email passed the free checks: current officeholders still serving
(seat up in 2027 first, then 2028, then 2029+; smallest races first), then candidates whose election is at
least 30 days off. --limit keeps this to the next batch to be sent (30 a day is about 930 a month).
Only a PERSONAL or CAMPAIGN site counts: city, county, school-board and other government pages don't.
Reads Brave's search results only. It never downloads a candidate's website and never collects an
email from one. Sets has_good_website: true = a campaign site appears in the results (its URL is
stored, nothing else) and the contact becomes skipped_has_site; false = none found, so the contact
goes on to the public-records email lookup. Each contact is checked once (enriched_at).

Brave limit: at most 999 searches in any 31 days (MONTHLY_LIMIT, deliberately not a dashboard setting).
Each search is counted in the database *before* it's sent, so a crash can't undercount.
"""
import json
import os
import re
import time
from datetime import date, timedelta
from urllib.parse import urlparse

import httpx

from pipeline import db, verify
from pipeline.officeholders import GOV
from pipeline.sources import last_name, now

BRAVE = "https://api.search.brave.com/res/v1/web/search"
MONTHLY_LIMIT = 999  # past this Brave bills the card. Rolling 31 days, so no billing month can exceed it.
WINDOW_DAYS = 31
MIN_LEAD_DAYS = 30  # an election closer than this is too late to email, so no search is spent on it
NOT_CAMPAIGN = ("facebook.com", "instagram.com", "x.com", "twitter.com", "linkedin.com", "youtube.com", "tiktok.com",
                "ballotpedia.org", "wikipedia.org", "patch.com", "dailyherald.com", "shawlocal.com", "chicagotribune.com",
                "suntimes.com", "nbcchicago.com", "wttw.com", "goodparty.org", "votesmart.org", "linktr.ee", "actblue.com",
                "winred.com", "chicagopolitics.org", "openstates.org", "pluralpolicy.com", "legistorm.com")


def letters(s: str) -> str:
    return re.sub(r"[^a-z]", "", s.lower())


def is_campaign_site(url: str, full_name: str) -> bool:
    """Own-domain site whose host contains the person's last name, e.g. electjanesmith.com, smith4d62.org."""
    host = urlparse(url).netloc.lower().removeprefix("www.")
    if not host or host.endswith((".gov", ".edu", ".us")) or host.endswith(NOT_CAMPAIGN) or GOV.search(host):
        return False
    last = letters(last_name(full_name))
    return len(last) >= 3 and last in letters(host.rsplit(".", 1)[0])


def is_listed_site(url: str | None) -> bool:
    """A website the official list gives for the candidate. Social pages and government pages don't count."""
    u = (url or "").strip().lower()
    host = urlparse(u if "//" in u else "//" + u).netloc.removeprefix("www.")
    return "." in host and " " not in host and "@" not in host and not host.endswith((".gov", ".us", *NOT_CAMPAIGN))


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


def month_spent(headers) -> bool:
    """Brave's counts are "per-second, per-month". A monthly limit of 0 means the plan has no fixed quota
    (pay-as-you-go credits), so only our 999 counter applies. A real quota that's used up stops us too."""
    def month(name):
        parts = (headers.get(name) or "").split(",")
        return int(parts[1]) if len(parts) > 1 and parts[1].strip().isdigit() else None
    limit, left = month("X-RateLimit-Limit"), month("X-RateLimit-Remaining")
    return bool(limit) and left is not None and left <= 0


def search(full_name: str, jurisdiction: str, state: str, key: str) -> list[str]:
    reserve_search()
    words = re.sub(r'["“].+?["”]', "", full_name).split()
    q = f'"{words[0]} {last_name(full_name)}" {jurisdiction} {state}'
    r = httpx.get(BRAVE, params={"q": q, "count": 10}, timeout=30,
                  headers={"X-Subscription-Token": key, "Accept": "application/json"})
    r.raise_for_status()
    if month_spent(r.headers):
        raise LimitReached("Brave reports this month's free searches are used up")
    time.sleep(1.1)  # free plan: 1 query per second
    return [x["url"] for x in r.json().get("web", {}).get("results", [])]


def check(c: dict, key: str) -> tuple[dict, bool]:
    """Returns (fields to save, whether a search was spent). Only search-result URLs are looked at."""
    fields, searched = {"enriched_at": now()}, False
    site = c["website_url"] if is_listed_site(c["website_url"]) else None  # the official list already says so
    if not site:
        searched = True
        site = next((u for u in search(c["full_name"], c["jurisdiction"] or "", c["state"] or "", key)
                     if is_campaign_site(u, c["full_name"])), None)
    fields["has_good_website"] = bool(site)
    if site:
        fields["website_url"] = site
        if c["status"] == "new":
            fields["status"] = "skipped_has_site"  # never emailed, verified or drafted
    return fields, searched


def queue(n: int) -> list[dict]:
    """The next contacts to check, in send priority order."""
    base = lambda: (db.client().table("contacts").select("*").is_("enriched_at", "null").eq("status", "new")
                    .eq("email_check", "pass").eq("test_run", False))
    today = date.today().isoformat()
    rows = (base().eq("contact_type", "officeholder").gt("term_end", today).or_(f"next_election.is.null,next_election.gt.{today}")
            .order("next_election_year").order("jurisdiction_votes").order("id").limit(n).execute().data)
    if len(rows) < n:
        rows += (base().eq("contact_type", "candidate")
                 .gte("election_date", (date.today() + timedelta(days=MIN_LEAD_DAYS)).isoformat())
                 .order("election_date").order("id").limit(n - len(rows)).execute().data)
    return rows


def run(limit: int = 30) -> str:
    if db.get_setting("website_check_enabled", "false") != "true":
        return "website check is off (Settings > website_check_enabled): nothing searched"
    key = os.environ.get("BRAVE_API_KEY")
    if not key:
        raise RuntimeError("Set BRAVE_API_KEY in .env (free plan at api-dashboard.search.brave.com)")
    run_id = db.insert("runs", {"job": "enrich", "summary": "running"})[0]["id"]
    searches = checked = sites = 0
    stopped = ""
    try:
        verify.free_pass()  # free checks first, so searches are only spent on addresses that can work
        todo = queue(limit * 3)
        for c in todo:
            if searches >= limit:
                break
            try:
                fields, searched = check(c, key)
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
        summary = (f"{checked} checked, {searches} searches, {sites} have their own site, {checked - sites} don't; "
                   f"{searches_used()}/{MONTHLY_LIMIT} Brave searches used in {WINDOW_DAYS} days{stopped}")
        db.update("runs", {"finished_at": now(), "ok": True, "summary": summary}, id=run_id)
        return summary
    except Exception as e:
        db.update("runs", {"finished_at": now(), "ok": False, "summary": repr(e)[:500]}, id=run_id)
        raise
