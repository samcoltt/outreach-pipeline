"""City of Fort Worth Secretary: 2027 general election (May 1) candidates for Mayor and Council (HTML).

Each office has a page listing candidates and their filings. Before the Jan 13 - Feb 12, 2027 filing
window these are people who filed a Campaign Treasurer Appointment (the first step to run). The
treasurer PDFs are scanned images, so only the name, office and filing date are read.
"""
import re
from datetime import datetime
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from pipeline.sources import cache_raw, candidate, get

INDEX = "https://www.fortworthtexas.gov/departments/citysecretary/elections"
ELECTION_DATE = "2027-05-01"
NOT_NAMES = ("Election Filings", "Check Back For Updates")

SOURCE = {"state": "TX", "name": "City of Fort Worth: 2027 Mayor and Council candidates", "kind": "candidate_list",
          "url": INDEX, "parser": "fortworth", "notes": "Public filing pages. No commercial-use limits found."}


def office_pages(index_html: str) -> list[str]:
    soup = BeautifulSoup(index_html, "html.parser")
    links = {urljoin(INDEX, a["href"]) for a in soup.find_all("a", href=re.compile(r"-candidates-election-filings$"))}
    if not links:
        raise RuntimeError("No candidate pages linked from the Fort Worth elections page; the layout changed")
    return sorted(links)


def race(url: str) -> tuple[str, str]:
    m = re.search(r"district-(\d+)-candidates", url)
    return ("Council Member", f"Fort Worth District {m.group(1)}") if m else ("Mayor", "City of Fort Worth")


def parse(html: str, url: str) -> list[dict]:
    office, jurisdiction = race(url)
    main = BeautifulSoup(html, "html.parser").find("main") or BeautifulSoup(html, "html.parser")
    out = {}
    for table in main.find_all("table"):
        rows = [" ".join(tr.get_text(" ").split()) for tr in table.find_all("tr")]
        if not any("2027" in r for r in rows):
            continue
        name = next((h.get_text(" ", strip=True) for h in table.find_all_previous(["h3", "h4"])
                     if h.get_text(strip=True) not in NOT_NAMES), None)
        if not name:
            continue
        dates = [datetime.strptime(d.replace("Sept.", "Sep."), "%b. %d, %Y" if "." in d else "%B %d, %Y")
                 for d in re.findall(r"[A-Z][a-z]{2,4}\.? \d{1,2}, \d{4}", " ".join(rows))]
        pdf = table.find("a", href=True)
        row = candidate(full_name=name, office=office, jurisdiction=jurisdiction, state="TX", election_date=ELECTION_DATE,
                        filing_date=min(dates).date().isoformat() if dates else None,
                        source_url=urljoin(url, pdf["href"]) if pdf else url)
        if name not in out or (row["filing_date"] or "9") < (out[name]["filing_date"] or "9"):
            out[name] = row  # one row per person; keep the earliest filing
    return list(out.values())


def fetch() -> list[dict]:
    out = []
    for url in office_pages(get(INDEX).text):
        html = get(url).text
        cache_raw("fortworth", url.rsplit("/", 1)[1] + ".html", html)
        out += parse(html, url)
    return out
