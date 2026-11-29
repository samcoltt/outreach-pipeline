"""Washington: VoteWA candidate lists, through the page's own "Export to CSV" button (includes emails).

The emails shown on the page are scrambled against harvesting; we don't decode them, we use the site's
own download. One download per upcoming election. Filing week is in May, so most are empty until then.
"""
import csv
import io
import re
from datetime import date

import httpx
from bs4 import BeautifulSoup

from pipeline.sources import FEDERAL, USER_AGENT, _wait_turn, cache_raw, candidate, get

URL = "https://voter.votewa.gov/CandidateList.aspx"
SOURCE = {"state": "WA", "name": "VoteWA: candidate lists", "kind": "candidate_list", "url": URL, "parser": "washington",
          "notes": "Public list with emails. RCW 42.56.070 bars agencies from giving out lists of individuals for "
                   "commercial purposes; Sam chose to include Washington (2026-11-29)."}


def upcoming(html: str, today: date) -> list:
    """[(election id, date)] from the page's election dropdown, today or later, earliest first."""
    options = BeautifulSoup(html, "html.parser").select("select[name$=ddlElection] option")
    if not options:
        raise RuntimeError("No election dropdown on the VoteWA candidate list; the page changed")
    out = []
    for o in options:
        if m := re.search(r"\((\d\d)/(\d\d)/(\d{4})\)", o.get_text()):
            when = f"{m[3]}-{m[1]}-{m[2]}"
            if when >= today.isoformat():
                out.append((o["value"], when))
    return sorted(out, key=lambda x: x[1])


def parse(text: str, election_date: str, url: str) -> list[dict]:
    return [candidate(full_name=r["Name"], office=r["Race"], jurisdiction=r["District"], state="WA",
                      election_date=election_date, email=r.get("Email"), phone=r.get("Phone"), source_url=url)
            for r in csv.DictReader(io.StringIO(text))
            if r.get("Name") and not FEDERAL.search(f'{r["District Type"]} {r["Race"]}')]


def export(election: str) -> str:
    url = f"{URL}?e={election}"
    page = get(url)
    soup = BeautifulSoup(page.text, "html.parser")
    form = {i["name"]: i.get("value", "") for i in soup.find_all("input", type="hidden") if i.get("name")}
    for sel in soup.find_all("select"):
        form[sel["name"]] = (sel.find("option", selected=True) or sel.find("option")).get("value", "")
    button = soup.find("input", attrs={"name": re.compile("ExportToCsvButton")})
    if not button:
        return ""  # nobody has filed yet: the table and its buttons aren't shown
    form[button["name"]] = " "
    _wait_turn("voter.votewa.gov")
    r = httpx.post(url, data=form, headers={"User-Agent": USER_AGENT}, cookies=page.cookies, timeout=120)
    r.raise_for_status()
    cache_raw("washington", f"e{election}.csv", r.content)
    return r.content.decode("utf-8-sig", "replace")


def fetch() -> list[dict]:
    people = {}
    for election, when in upcoming(get(URL).text, date.today()):
        for c in parse(export(election), when, f"{URL}?e={election}"):
            # earliest election first, so a person keeps their next election date
            people.setdefault((c["full_name"].lower(), c["office"].lower(), c["jurisdiction"].lower()), c)
    return list(people.values())
