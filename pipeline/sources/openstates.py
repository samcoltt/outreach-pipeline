"""Current state legislators from the Open States API v3 (docs: v3.openstates.org/docs)."""
import os
from urllib.parse import urlparse

from pipeline.sources import cache_raw, get

API = "https://v3.openstates.org/people"
STATES = {"IL": "Illinois", "WI": "Wisconsin", "TX": "Texas"}
LOWER_NAME = {"WI": "Assembly"}  # the others call their lower chamber the House
NOT_PERSONAL = ("wikipedia.org", "ballotpedia.org", "openstates.org", "pluralpolicy.com")

SOURCE = {
    "state": "IL/WI/TX",
    "name": "Open States: state legislators",
    "kind": "api",
    "url": "https://v3.openstates.org/docs",
    "parser": "openstates",
    "notes": "Public domain data; commercial use allowed, no attribution required, but don't imply "
             "Open States/Plural endorses us (open.pluralpolicy.com/tos). Free API key; limits unpublished.",
}


def personal_site(links: list[dict]) -> str | None:
    """First link that isn't a government page or a wiki: usually the legislator's own site."""
    for link in links or []:
        host = urlparse(link["url"]).netloc.lower()
        if not host.endswith(".gov") and not host.endswith(NOT_PERSONAL):
            return link["url"]
    return None


def to_contact(p: dict, state: str) -> dict:
    role = p["current_role"]
    chamber = "Senate" if role["org_classification"] == "upper" else LOWER_NAME.get(state, "House")
    offices = sorted(p.get("offices") or [], key=lambda o: o.get("classification") != "district")
    return {
        "full_name": p["name"],
        "first_name": p.get("given_name") or p["name"].split()[0],
        "office": f"State {role['title']}",
        "jurisdiction": f"{chamber} District {role['district']}",
        "state": state,
        "contact_type": "officeholder",
        "email": p.get("email") or None,
        "phone": next((o["voice"] for o in offices if o.get("voice")), None),
        "website_url": personal_site(p.get("links")),
        "source_url": p["openstates_url"],
    }


def fetch() -> list[dict]:
    key = os.environ.get("OPENSTATES_API_KEY")
    if not key:
        raise RuntimeError("Set OPENSTATES_API_KEY in .env (free at open.pluralpolicy.com)")
    out = []
    for state, name in STATES.items():
        for chamber in ("lower", "upper"):  # "legislature" returns nobody; members belong to a chamber
            page = 1
            while True:
                r = get(API, headers={"X-API-KEY": key}, params={
                    "jurisdiction": name, "org_classification": chamber, "per_page": 50, "page": page,
                    "include": ["offices", "links"]})
                cache_raw("openstates", f"{state}-{chamber}-{page}.json", r.text)
                data = r.json()
                out += [to_contact(p, state) for p in data["results"]]
                if page >= data["pagination"]["max_page"]:
                    break
                page += 1
    return out
