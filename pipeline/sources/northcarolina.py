"""North Carolina State Board of Elections: yearly candidate list CSV (includes emails).

Read from dl.ncsbe.gov, the Board's own download host. 2027 municipal filing is in July 2027.
"""
import csv
import io
from datetime import date

import httpx

from pipeline.sources import FEDERAL, cache_raw, candidate, get, tidy_name

URL = "https://dl.ncsbe.gov/Elections/{year}/Candidate%20Filing/Candidate_Listing_{year}.csv"
SOURCE = {"state": "NC", "name": "NCSBE: candidate list", "kind": "candidate_list",
          "url": "https://www.ncsbe.gov/results-data/candidate-lists", "parser": "northcarolina",
          "notes": "Public candidate list with emails. No commercial-use limits found. Street addresses are not stored."}


def parse(text: str, url: str) -> list[dict]:
    out = []
    for r in csv.DictReader(io.StringIO(text)):
        if FEDERAL.search(r["contest_name"]):
            continue
        m, d, y = r["election_dt"].split("/")
        out.append(candidate(full_name=tidy_name(r["name_on_ballot"]), office=r["contest_name"].title(),
                             jurisdiction=f'{r["county_name"].title()} County', state="NC",
                             election_date=f"{y}-{m}-{d}", email=r["email"], phone=r["phone"], source_url=url))
    return out


def fetch() -> list[dict]:
    people, today = {}, date.today()
    for year in (today.year, today.year + 1):
        url = URL.format(year=year)
        try:
            data = get(url).content
        except httpx.HTTPStatusError as e:
            if e.response.status_code in (403, 404):  # that year's list isn't posted yet
                continue
            raise
        cache_raw("northcarolina", f"{year}.csv", data)
        for c in sorted(parse(data.decode("cp1252"), url), key=lambda c: c["election_date"]):
            if c["election_date"] >= today.isoformat():
                people.setdefault((c["full_name"].lower(), c["office"].lower()), c)  # listed once per county
    return list(people.values())
