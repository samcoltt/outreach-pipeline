"""Offline check of the Open States field mapping. Run: python -m tests.test_openstates"""
from pipeline.sources.openstates import to_contact

SAMPLE = {  # trimmed from a real API response
    "name": "Aarón Ortíz", "given_name": "Aarón", "email": "district@repaaronortiz.com",
    "openstates_url": "https://openstates.org/person/aaron-ortiz-55w0dTiU98bQQfi62NSQ68/",
    "current_role": {"title": "Representative", "org_classification": "lower", "district": "1"},
    "links": [{"url": "https://ilga.gov/house/Rep.asp?GA=103&MemberID=3148"}, {"url": "https://repaaronortiz.com/"}],
    "offices": [{"classification": "capitol", "voice": "217-782-1117"}, {"classification": "district", "voice": "773-236-0117"}],
}


def main():
    c = to_contact(SAMPLE, "IL")
    assert c["office"] == "State Representative" and c["jurisdiction"] == "House District 1", c
    assert c["contact_type"] == "officeholder" and c["state"] == "IL"
    assert c["phone"] == "773-236-0117", "district office phone should win"
    assert c["website_url"] == "https://repaaronortiz.com/", "should skip .gov links"
    assert to_contact({**SAMPLE, "current_role": {**SAMPLE["current_role"], "org_classification": "lower"}}, "WI")["jurisdiction"] == "Assembly District 1"
    assert to_contact({**SAMPLE, "links": [], "email": ""}, "IL")["website_url"] is None
    print("PASS")


if __name__ == "__main__":
    main()
