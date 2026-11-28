"""DuPage County Clerk: unofficial candidate listing PDF for the April 6, 2027 consolidated election.
For now it covers school districts; the clerk posts the full list ~45 days before the election."""
import io
import re

import pdfplumber

from pipeline.sources import cache_raw, candidate, get

PAGE = "https://www.dupagecounty.gov/elected_officials/election_and_voter_information/candidate_information/candidate_listings.php"
ELECTION_DATE = "2027-04-06"
# "<name> <street address> <City>, IL <zip> <mm/dd/yyyy> <time>" ; addresses start with a number, a
# DuPage grid number like 0N644, or a PO box. We keep only the name, never the street address.
CAND = re.compile(r"^(?P<name>.+?)\s+(?:\d+[NSEW]?\d*\s|P\.?\s?O\.?\s+Box).*?,\s*IL\s+\d{5}\s+(?P<filed>\d{1,2}/\d{1,2}/\d{4})")
SKIP = re.compile(r"^(\d+$|20\d\d Consolidated|Unofficial Candidate|No Candidate|Unexpired|Congressional Township|serve from|congressional|township\.)")

SOURCE = {"state": "IL", "name": "DuPage County Clerk: 2027 consolidated candidates", "kind": "candidate_list",
          "url": PAGE, "parser": "dupage",
          "notes": "Unofficial candidate listing PDF. No commercial-use limits found. Street addresses are not stored."}


def latest_pdf(html: str) -> str:
    m = re.search(r'"([^"]*/2027CE/[^"]*Candidate Listing\.pdf[^"]*)"', html)
    if not m:
        raise RuntimeError("No 2027CE Candidate Listing PDF link on the DuPage listings page; the page layout changed")
    return m.group(1).replace(" ", "%20")


def mdy(s: str) -> str:
    m, d, y = s.split("/")
    return f"{y}-{int(m):02d}-{int(d):02d}"


def parse(text: str, url: str) -> list[dict]:
    out, section, office = [], None, None
    for line in (l.strip() for l in text.splitlines()):
        if not line or SKIP.match(line):
            continue
        if m := CAND.match(line):
            if office:
                out.append(candidate(full_name=" ".join(m["name"].split()), office=office, jurisdiction=section,
                                     state="IL", election_date=ELECTION_DATE, filing_date=mdy(m["filed"]), source_url=url))
        elif " Vote for " in f" {line} ":
            race = line.split(" Vote for ")[0].strip().rstrip(" -")
            office = race[len(section):].strip() if section and race.startswith(section) else race
            office = office or race
            if "Board of Education" in office:
                office = "School Board Member"
        else:
            section, office = line, None
    return out


def fetch() -> list[dict]:
    url = latest_pdf(get(PAGE).text)
    pdf = get(url).content
    cache_raw("dupage", "2027CE_Candidate_Listing.pdf", pdf)
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        text = "\n".join(p.extract_text() or "" for p in doc.pages)
    return parse(text, url)
