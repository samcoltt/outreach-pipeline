"""City of Madison Clerk: 2027 spring election filings (Mayor, Common Council, MMSD board) (HTML).

The page lists everyone who has filed anything; people who filed only a Declaration of
Non-candidacy (not running again) are skipped. It fills in through the Jan 5, 2027 deadline.
"""
from bs4 import BeautifulSoup

from pipeline.sources import cache_raw, candidate, get

URL = "https://www.cityofmadison.com/clerk/elections-voting/candidates-campaigns/candidate-filings"
YEAR, ELECTION_DATE = "2027", "2027-04-06"

SOURCE = {"state": "WI", "name": "City of Madison Clerk: 2027 spring candidates", "kind": "candidate_list",
          "url": URL, "parser": "madison", "notes": "Public filing list. No commercial-use limits found."}


def race(section: str, sub: str | None) -> tuple[str, str] | None:
    """(office, jurisdiction) for a section heading plus its District/Seat subheading."""
    s = section.lower()
    if s == "mayor":
        return "Mayor", "City of Madison"
    if "common council" in s and sub:
        return "Alder", f"Madison {sub}"
    if "school" in s:
        return "School Board Member" + (f", {sub}" if sub else ""), "Madison Metropolitan School District"
    return None


def parse(html: str) -> list[dict]:
    main = BeautifulSoup(html, "html.parser").find("main") or BeautifulSoup(html, "html.parser")
    out, on, section, sub = [], False, None, None
    for el in main.find_all(["h2", "h3"]):
        text = " ".join(el.get_text(" ").split())
        if el.name == "h2":
            if text.endswith("Candidate Filings"):
                on = text.startswith(YEAR)  # stop at an older year's list
            section, sub = text, None
            continue
        if not on or not section:
            continue
        if text.startswith(("District ", "Seat ")):
            sub = text
            continue
        filings = []
        for p in el.find_next_siblings():
            if p.name in ("h2", "h3"):
                break
            filings.append(p.get_text(" ", strip=True))
        where = race(section, sub)
        if where and not any("Non-candidacy" in f for f in filings):
            out.append(candidate(full_name=text, office=where[0], jurisdiction=where[1], state="WI",
                                 election_date=ELECTION_DATE, source_url=URL))
    return out


def fetch() -> list[dict]:
    html = get(URL).text
    cache_raw("madison", "filings.html", html)
    return parse(html)
