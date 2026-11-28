"""Offline checks for the public-records lookup. Run: python -m tests.test_records"""
from pipeline import records
from pipeline.sources import fortworth_apps

PAGE = """<main><h1>2027 General Election District 6 Candidates</h1>
<h3>Dr. Jane Q. Public</h3><h4>Election Filings</h4><table>
<tr><td>Appointment of Campaign Treasurer <a href="/files/cta.pdf">PDF</a></td></tr>
<tr><td>Application for a Place on the Ballot <a href="/files/public-app.pdf">PDF</a></td></tr></table>
<h3>Check Back For Updates</h3></main>"""


def main():
    rows = fortworth_apps.applications(PAGE, "https://www.fortworthtexas.gov/x/district-6-candidates-election-filings")
    assert rows == [{"name": "Dr. Jane Q. Public", "office": "Council Member", "jurisdiction": "Fort Worth District 6",
                     "pdf": "https://www.fortworthtexas.gov/files/public-app.pdf"}], rows  # treasurer form ignored

    # Same person, same race: matches. Same name in another district: doesn't.
    assert records.norm("Dr. Jane Q. Public", "Fort Worth District 6") == records.norm("Jane Public", "Fort Worth District 6")
    assert records.norm("Jane Public", "Fort Worth District 6") != records.norm("Jane Public", "Fort Worth District 7")

    # Only a real address is ever saved; blanks and junk give None. Never a guessed one.
    assert fortworth_apps.parse_answer("jane@x.com\nCONFIDENT") == ("jane@x.com", True, "")
    assert fortworth_apps.parse_answer("jane@x.com\nUNSURE\n\nthe j is cut off")[1:] == (False, "the j is cut off")
    for junk in ["NONE", "", "jane at x dot com", "I can't read it"]:
        assert fortworth_apps.parse_answer(junk)[0] is None, junk

    assert records.unsure({"notes": records.UNSURE + ": read from handwriting"})
    assert not records.unsure({"notes": None}) and not records.unsure(None)
    print("PASS")


if __name__ == "__main__":
    main()
