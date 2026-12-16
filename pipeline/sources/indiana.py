"""Indiana Election Division: statewide candidate list (Excel). No emails are published.

The 2027 municipal list posts after the Feb 5, 2027 filing deadline; until then this returns nothing.
Candidates are saved with office and town only, so the records step marks them no_public_email.
(The declaration form asks for an email, but no county was found posting the filled-in forms.)
"""
import io
import re
from datetime import date, datetime
from urllib.parse import urljoin

import openpyxl
from bs4 import BeautifulSoup

from pipeline.sources import FEDERAL, cache_raw, candidate, get, tidy_name

PAGE = "https://www.in.gov/sos/elections/candidate-information/"
SOURCE = {"state": "IN", "name": "Indiana Election Division: candidate list", "kind": "candidate_list", "url": PAGE,
          "parser": "indiana", "notes": "Public list, no emails or contact details. No commercial-use limits found."}
LIST_EXPECTED_BY = date(2027, 3, 1)  # a few weeks past the Feb 5, 2027 filing deadline


def list_links(html: str, today: date) -> list[str]:
    """Links named like '2027 Primary Candidate List' for this year or later."""
    links = BeautifulSoup(html, "html.parser").find_all("a", href=True)
    if not any(re.search("candidate list", a.get_text(), re.I) for a in links):
        # Between elections the Division takes the old lists down and links none (true since early Dec 2026).
        # The 2027 list posts after the Feb 5, 2027 filing deadline, so only call it a layout change after that.
        if today < LIST_EXPECTED_BY:
            return []
        raise RuntimeError("No candidate list linked from the Indiana candidate page; the layout changed")
    out = []
    for a in links:
        m = re.search(r"(20\d\d)\b.*candidate list", a.get_text(" ", strip=True), re.I)
        if m and int(m[1]) >= today.year:
            out.append(urljoin(PAGE, a["href"]))
    return out


def parse(rows: list, url: str) -> list[dict]:
    """Both layouts the Division uses: one flat table, or 'OFFICE CATEGORY:' blocks."""
    cells = [[v.strftime("%Y-%m-%d") if isinstance(v, datetime) else str(v or "").strip() for v in r] for r in rows]
    election = next((m for r in cells[:10] for v in r if (m := re.search(r"ELECTION\s*-\s*(\d+)/(\d+)/(20\d\d)", v))), None)
    if not election:
        raise RuntimeError("Indiana list has no election date in its header")
    election_date = f"{election[3]}-{int(election[1]):02d}-{int(election[2]):02d}"
    out, category, flat = [], None, False
    for r in cells:
        r = r + [""] * 5
        if r[0] == "OFFICE" and r[1] == "CANDIDATE NAME":
            flat = True
        elif r[0] == "OFFICE CATEGORY:":
            category = r[1]
        elif r[0] != "BALLOT NAME":
            office, name, place = (r[0], r[1], r[3]) if flat else (category, r[0], r[2])
            if office and name and place and not FEDERAL.search(f"{office} {place}"):
                out.append(candidate(full_name=tidy_name(name), office=office.title(), jurisdiction=place, state="IN",
                                     election_date=election_date, source_url=url))
    return out


def fetch() -> list[dict]:
    out, today = [], date.today().isoformat()
    for url in list_links(get(PAGE).text, date.today()):
        data = get(url).content
        cache_raw("indiana", "candidates.xlsx", data)
        sheet = openpyxl.load_workbook(io.BytesIO(data), read_only=True).active
        # this year's lists stay linked after their election, so drop the past ones
        out += [c for c in parse([list(r) for r in sheet.iter_rows(values_only=True)], url) if c["election_date"] >= today]
    return out
