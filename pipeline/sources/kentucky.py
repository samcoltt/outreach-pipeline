"""Kentucky Secretary of State: candidate filings for the next election, "List All Candidates" (includes emails).

County-clerk filings live on a separate page and are not read (county offices aren't on the 2027 ballot).
Filing for the May 2027 primary closes Jan 8, 2027, so the list grows until then.
"""
import re
from datetime import date, timedelta

import httpx
from bs4 import BeautifulSoup

from pipeline.sources import FEDERAL, USER_AGENT, _wait_turn, cache_raw, candidate, get

URL = "https://web.sos.ky.gov/CandidateFilings/default.aspx"
SOURCE = {"state": "KY", "name": "Kentucky SOS: candidate filings", "kind": "candidate_list", "url": URL,
          "parser": "kentucky", "notes": "Public filing list with emails. No commercial-use limits stated. "
                                         "PO box addresses are not stored."}


def primary_date(year: int) -> str:
    """Kentucky primary: the first Tuesday after the third Monday in May."""
    first = date(year, 5, 1)
    return (first + timedelta(days=(0 - first.weekday()) % 7 + 15)).isoformat()


def parse(html: str) -> list[dict]:
    soup = BeautifulSoup(html, "html.parser")
    election = re.search(r"Election:\s*(20\d\d) (Primary|General) Election", soup.get_text(" ", strip=True))
    if not election:
        raise RuntimeError("Kentucky filing page shows no election name; the page changed")
    year = int(election[1])
    if election[2] == "Primary":
        when = primary_date(year)
    else:  # Tuesday after the first Monday in November
        first = date(year, 11, 1)
        when = (first + timedelta(days=(0 - first.weekday()) % 7 + 1)).isoformat()
    out = []
    for table in soup.find_all("table"):
        rows = [[td.get_text(" ", strip=True) for td in tr.find_all("td")] for tr in table.find_all("tr")]
        if not rows or rows[0][:1] != ["Name"]:
            continue  # the search form is a table too
        for r in rows[1:]:
            if len(r) < 4 or not r[0] or FEDERAL.search(r[2]):
                continue
            name, contact, office, district = r[:4]
            email = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", contact)
            out.append(candidate(full_name=name, office=office, state="KY", election_date=when, source_url=URL,
                                 jurisdiction=f"Kentucky {district} District" if district else "Kentucky",
                                 email=email[0] if email else None))
    return out


def fetch() -> list[dict]:
    page = get(URL)
    soup = BeautifulSoup(page.text, "html.parser")
    form = {i["name"]: i.get("value", "") for i in soup.find_all("input", type="hidden") if i.get("name")}
    for sel in soup.find_all("select"):
        option = sel.find("option", selected=True) or sel.find("option")
        form[sel["name"]] = option.get("value", option.get_text())
    form["ctl00$MainContent$bListAll"] = "List All Candidates"
    _wait_turn("web.sos.ky.gov")
    r = httpx.post(str(page.url), data=form, headers={"User-Agent": USER_AGENT}, cookies=page.cookies,
                   timeout=60, follow_redirects=True)
    r.raise_for_status()
    cache_raw("kentucky", "candidates.html", r.content)
    return parse(r.text)
