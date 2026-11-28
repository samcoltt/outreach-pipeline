"""Cook County Clerk: suburban Cook candidates for the April 6, 2027 consolidated election.
The clerk's candidate-filing page loads this JSON feed; we read the feed directly."""
import re

from pipeline.sources import cache_raw, candidate, get

PAGE = "https://www.cookcountyclerkil.gov/elections/results-and-election-data/election-results/candidate-filing"
FEED = "https://www.cookcountyclerkil.gov/api/Candidate/GetCandidateFilingList"
ELECTION_CODE, ELECTION_DATE = "040627", "2027-04-06"
DROPPED = {"Removed", "Withdrawn"}

SOURCE = {"state": "IL", "name": "Cook County Clerk: 2027 consolidated candidates", "kind": "candidate_list",
          "url": PAGE, "parser": "cook",
          "notes": "Public candidate filing list. No commercial-use limits found on the clerk's site."}


def to_contact(f: dict) -> dict | None:
    if f.get("Status") in DROPPED:
        return None
    school = "School" in (f.get("JurisdictionType") or "")
    return candidate(
        full_name=" ".join(f["FullName"].split()), first_name=re.sub(r"(\s+[A-Za-z]\.?)+$", "", f.get("FirstName") or "").strip() or None,  # "JeTuan E." -> "JeTuan"
        office="School Board Member" if school and f["Office"] == "Board Member" else f["Office"],
        jurisdiction=f["Jurisdiction"], state="IL", election_date=ELECTION_DATE,
        filing_date=(f.get("FilingDateOriginal") or "")[:10] or None, source_url=PAGE)


def fetch() -> list[dict]:
    r = get(FEED, params={"electionCode": ELECTION_CODE, "status": "A", "language": "en"})
    cache_raw("cook", f"{ELECTION_CODE}.json", r.text)
    return [c for c in map(to_contact, r.json()["CandidateFilings"] or []) if c]
