"""Dane County Clerk: candidates registered for county office, from the Word file on the Ballot Information page.

The county posts "Candidates-Registered-<Season>-<Year>.docx". Spring 2027 isn't posted yet (filing closes
Jan 5, 2027), so until then this returns nothing. Spring 2027 has few county races; the big one is the
County Board in spring 2028 (change LIST to "Spring-2028" then).
"""
import io
import re
from urllib.parse import urljoin

import docx
from bs4 import BeautifulSoup

from pipeline.sources import cache_raw, candidate, get

PAGE = "https://elections.countyofdane.com/Ballot-Information"
LIST, ELECTION_DATE = "Spring-2027", "2027-04-06"
PARTY = re.compile(r"\b(party|independent|nonpartisan)\b", re.I)

SOURCE = {"state": "WI", "name": "Dane County Clerk: spring 2027 county candidates", "kind": "candidate_list",
          "url": PAGE, "parser": "dane",
          "notes": "Word file of registered county candidates; Spring 2027 list posts after the Jan 5, 2027 deadline. "
                   "Home towns are listed but not stored. No commercial-use limits found."}


def parse(data: bytes, url: str) -> list[dict]:
    out = []
    for table in docx.Document(io.BytesIO(data)).tables:
        for row in table.rows[1:]:  # first row is the header
            office = " ".join(row.cells[0].text.split())
            blocks, block = [], []
            lines = [line for p in row.cells[1].paragraphs for line in (p.text.splitlines() or [""])]
            for text in [line.strip() for line in lines] + [""]:  # blank lines separate candidates
                if text:
                    block.append(text)
                elif block:
                    blocks.append(block)
                    block = []
            for b in blocks:
                name = re.sub(r"\s*\(I\)\s*$", "", b[0]).strip()  # (I) = incumbent
                if office and name and not PARTY.search(name):
                    out.append(candidate(full_name=name, office=office, jurisdiction="Dane County", state="WI",
                                         election_date=ELECTION_DATE, source_url=url))
    return out


def fetch() -> list[dict]:
    soup = BeautifulSoup(get(PAGE).text, "html.parser")
    link = soup.find("a", href=re.compile(rf"Candidates-Registered-{LIST}\.docx$", re.I))
    if not link:
        return []  # not posted yet
    url = urljoin(PAGE, link["href"])
    data = get(url).content
    cache_raw("dane", url.rsplit("/", 1)[1], data)
    return parse(data, url)
