"""Louisiana Secretary of State: candidate inquiry, one official CSV export per parish (includes emails)."""
import csv
import io
from datetime import date

from bs4 import BeautifulSoup

from pipeline.sources import FEDERAL, cache_raw, candidate, get

BASE = "https://voterportal.sos.la.gov/CandidateInquiry"
SOURCE = {"state": "LA", "name": "Louisiana SOS: candidate inquiry", "kind": "candidate_list", "url": BASE,
          "parser": "louisiana", "notes": "Public candidate exports with emails. No commercial-use limits found. "
                                          "Home addresses, race and gender are in the file and are not stored."}


def upcoming(html: str, today: date) -> list:
    """[(election id, 'MM/DD/YYYY')] for elections today or later, earliest first."""
    options = BeautifulSoup(html, "html.parser").select("select#ElectionId option")
    if not options:
        raise RuntimeError("No election dropdown on the Louisiana candidate inquiry; the page changed")
    out = []
    for o in options:
        text = o.get_text(strip=True)
        m, d, y = text.split("/")
        if f"{y}-{m}-{d}" >= today.isoformat():
            out.append((f"{y}-{m}-{d}", o["value"], text))
    return [(election, text) for _, election, text in sorted(out)]


def parse(text: str, url: str) -> list[dict]:
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        if not r.get("OfficeTitle") or FEDERAL.search(r["OfficeTitle"]):
            continue
        m, d, y = r["Election"].split("/")
        name = " ".join(f'{r["BallotFirstName"]} {r["BallotLastName"]} {r["BallotSuffix"]}'.split())
        office = ", ".join(x for x in (r["OfficeTitle"], " ".join(r["OfficeTitleDescription"].split())) if x)
        out.append(candidate(full_name=name, office=office, jurisdiction=f'{r["Parish"].split(" - ")[0].title()} Parish',
                             state="LA", election_date=f"{y}-{m}-{d}", email=r["Email Address"], phone=r["Phone"],
                             source_url=url))
    return out


def fetch() -> list[dict]:
    people = {}
    for election, when in upcoming(get(BASE).text, date.today()):
        page = BeautifulSoup(get(f"{BASE}/ParishCandidate/Index", params={"electionId": election}).text, "html.parser")
        for option in page.select("select option"):
            parish, label = option.get("value"), option.get_text(strip=True)
            if parish in (None, "", "0"):
                continue
            r = get(f"{BASE}/ParishCandidate/Export",
                    params={"electionId": election, "electionDate": when, "parishId": parish, "parishName": label})
            cache_raw("louisiana", f"{election}-{parish}.csv", r.content)
            for c in parse(r.content.decode("utf-8-sig", "replace"), str(r.url)):
                # a race spanning parishes lists the same person in each: keep one
                people.setdefault((c["full_name"].lower(), c["office"].lower()), c)
    return list(people.values())
