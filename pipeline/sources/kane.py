"""Kane County Clerk: candidate list for the 2027 consolidated election (HTML)."""
import re

from bs4 import BeautifulSoup

from pipeline.sources import cache_raw, candidate, get

HOST = "https://applications.kanecountyil.gov"
INDEX = HOST + "/ElectionWebsite/en-US/Candidates"
ELECTION, ELECTION_DATE = "2027 Consolidated Election", "2027-04-06"

SOURCE = {"state": "IL", "name": "Kane County Clerk: 2027 consolidated candidates", "kind": "candidate_list",
          "url": INDEX, "parser": "kane", "notes": "Public candidate list. No commercial-use limits found."}


def list_url(index_html: str) -> str:
    soup = BeautifulSoup(index_html, "html.parser")
    dt = soup.find("dt", string=lambda s: s and s.strip() == ELECTION)
    link = dt and dt.find_next("a", href=re.compile(r"/Candidates/List/\d+/NP"))
    if not link:
        raise RuntimeError(f"No '{ELECTION}' list on the Kane candidates page; the page layout changed")
    return HOST + link["href"]


def parse(html: str, url: str) -> list[dict]:
    # Rows go: <h2>DISTRICT</h2>, then "DISTRICT FOR OFFICE (Vote for N)", then one linked name per row.
    out, district, office = [], None, None
    for row in BeautifulSoup(html, "html.parser").select("table tr"):
        text = " ".join(row.get_text(" ", strip=True).split())
        link = row.find("a", href=re.compile(r"/Candidates/Details/"))
        if row.find("h2"):
            district, office = text, None
        elif "(Vote for" in text:
            race = text.split("(Vote for")[0].strip()
            race = race[len(district):].strip() if district and race.upper().startswith(district.upper()) else race
            office = re.sub(r"^FOR ", "", race, flags=re.I).title()
            if "SCHOOL" in (district or "").upper() and "MEMBER" in race.upper():
                office = "School Board Member"
        elif link and district and office:
            out.append(candidate(full_name=" ".join(link.get_text().split()), office=office,
                                 jurisdiction=district.title(), state="IL", election_date=ELECTION_DATE,
                                 source_url=HOST + link["href"]))
    return out


def fetch() -> list[dict]:
    url = list_url(get(INDEX).text)
    html = get(url).text
    cache_raw("kane", "2027CE.html", html)
    return parse(html, url)
