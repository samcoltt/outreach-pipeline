"""Virginia Department of Elections: candidate lists (Excel) with Campaign Email and Campaign Website."""
import io
import re
from datetime import date, timedelta
from urllib.parse import urljoin

import openpyxl
from bs4 import BeautifulSoup

from pipeline.sources import FEDERAL, cache_raw, candidate, get

PAGE = "https://www.elections.virginia.gov/casting-a-ballot/candidate-list/"
SOURCE = {"state": "VA", "name": "Virginia ELECT: candidate lists", "kind": "candidate_list", "url": PAGE,
          "parser": "virginia", "notes": "Public candidate lists with campaign emails. No commercial-use limits found."}
MONTHS = "january february march april may june july august september october november december".split()


def election_date(title: str):
    """'2027 November Local Offices...' or '2027 January 7 Special...' -> ISO date, else None."""
    m = re.search(r"(20\d\d)[\s-]+(" + "|".join(MONTHS) + r")(?:[\s-]+(\d{1,2})\b)?", title, re.I)
    if not m:
        return None
    year, month = int(m[1]), MONTHS.index(m[2].lower()) + 1
    if m[3]:
        return date(year, month, int(m[3])).isoformat()
    first = date(year, month, 1)
    if month == 11:  # Tuesday after the first Monday
        return (first + timedelta(days=(0 - first.weekday()) % 7 + 1)).isoformat()
    if month == 6:  # primary: third Tuesday
        return (first + timedelta(days=(1 - first.weekday()) % 7 + 14)).isoformat()
    return None


def lists(html: str, today: date) -> list:
    """[(election date, link)] for upcoming candidate lists (a page or an .xlsx)."""
    links = [(a.get_text(" ", strip=True), urljoin(PAGE, a["href"]))
             for a in BeautifulSoup(html, "html.parser").find_all("a", href=True)
             if re.search("candidates? list", a.get_text(), re.I)]
    if not links:
        raise RuntimeError("No candidate lists linked from the Virginia page; the layout changed")
    dated = [(election_date(t), u) for t, u in links if not re.search("federal|previous", t, re.I)]
    return sorted({(d, u) for d, u in dated if d and d >= today.isoformat()})


def parse(rows: list, when: str, url: str) -> list[dict]:
    cells = [[str(v or "").strip() for v in r] for r in rows]
    head = next((i for i, r in enumerate(cells) if "Candidate Name" in r), None)
    if head is None:
        raise RuntimeError(f"No 'Candidate Name' column in {url}")
    out = []
    for r in (dict(zip(cells[head], r)) for r in cells[head + 1:]):
        if r.get("Candidate Name") and not FEDERAL.search(r["Office Title"]):
            office = ", ".join(x for x in (r["Office Title"], r.get("District", "")) if x)
            out.append(candidate(full_name=r["Candidate Name"], office=office, jurisdiction=r["Locality"].title(),
                                 state="VA", election_date=when, email=r.get("Campaign Email"),
                                 phone=r.get("Campaign Phone"), website_url=r.get("Campaign Website") or None,
                                 source_url=url))
    return out


def fetch() -> list[dict]:
    people = {}
    for when, link in lists(get(PAGE).text, date.today()):
        if not link.lower().endswith(".xlsx"):
            page = BeautifulSoup(get(link).text, "html.parser")
            link = next((urljoin(link, a["href"]) for a in page.find_all("a", href=True)
                         if a["href"].lower().endswith(".xlsx")), None)
            if not link:
                continue
        data = get(link).content
        cache_raw("virginia", link.rsplit("/", 1)[1], data)
        sheet = openpyxl.load_workbook(io.BytesIO(data), read_only=True).active
        for c in parse([list(r) for r in sheet.iter_rows(values_only=True)], when, link):
            people.setdefault((c["full_name"].lower(), c["office"].lower()), c)  # listed once per locality
    return list(people.values())
