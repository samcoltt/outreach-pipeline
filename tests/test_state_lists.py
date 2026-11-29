"""Offline checks for the state list parsers (IN, WA, LA, VA, NC) and how saving treats empty values.
Run: python -m tests.test_state_lists"""
from datetime import date, datetime

from pipeline import sources
from pipeline.sources import FEDERAL, indiana, kentucky, louisiana, northcarolina, virginia, washington

TODAY = date(2026, 11, 29)


def main():
    assert FEDERAL.search("US REPRESENTATIVE") and FEDERAL.search("Member U. S. House")
    assert not FEDERAL.search("State Representative") and not FEDERAL.search("Campus Board")

    # Indiana: both spreadsheet layouts, federal races left out
    head = [["ALL COUNTIES"], ["2027 PRIMARY ELECTION - 5/4/2027"]]
    flat = head + [["OFFICE", "CANDIDATE NAME", "POLITICAL PARTY", "DISTRICT", "DATE FILED"],
                   ["US SENATOR", "A Federal", "x", "Indiana", datetime(2027, 1, 7)],
                   ["MAYOR", "JANE DOE", "x", "City of Carmel", datetime(2027, 1, 7)]]
    blocks = head + [["OFFICE CATEGORY:", "MAYOR"], ["BALLOT NAME", "PARTY", "OFFICE TITLE", "FILED DATE"],
                     ["Jane Doe", "x", "City of Carmel", "1/7/2027"]]
    for rows in (flat, blocks):
        got = indiana.parse(rows, "u")
        assert [(c["full_name"], c["office"], c["jurisdiction"], c["election_date"], c["email"]) for c in got] == [
            ("Jane Doe", "Mayor", "City of Carmel", "2027-05-04", None)], got
    link = '<a href="/a.xlsx">2027 Primary Candidate List</a><a href="/b.xlsx">2024 Primary Candidate List</a>'
    assert indiana.list_links(link, TODAY) == ["https://www.in.gov/a.xlsx"]

    wa = ('"District Type","District","Race","Name","Email","Phone"\n'
          '"City","City of Kent","Mayor","Pat Roe","pat@example.com",""\n'
          '"Federal","Congressional District 1","U.S. Representative","No Thanks","n@example.com",""\n')
    assert [(c["full_name"], c["email"], c["election_date"]) for c in washington.parse(wa, "2027-11-02", "u")] == [
        ("Pat Roe", "pat@example.com", "2027-11-02")]
    menu = '<select name="x$ddlElection"><option value="906">GENERAL 2027 (11/02/2027)</option><option value="894">GENERAL 2025 (11/04/2025)</option></select>'
    assert washington.upcoming(menu, TODAY) == [("906", "2027-11-02")]

    menu = '<select id="ElectionId"><option value="2">12/12/2026</option><option value="1">11/03/2026</option></select>'
    assert louisiana.upcoming(menu, TODAY) == [("2", "12/12/2026")]
    la = ('Election,Parish,OfficeTitle,OfficeTitleDescription,BallotFirstName,BallotLastName,BallotSuffix,Email Address,Phone\n'
          '12/12/2026,ACADIA - 01,Mayor,City of  Rayne,Ann,Lee,,ann@example.com,\n')
    (c,) = louisiana.parse(la, "u")
    assert (c["full_name"], c["office"], c["jurisdiction"], c["election_date"]) == (
        "Ann Lee", "Mayor, City of Rayne", "Acadia Parish", "2026-12-12"), c

    assert virginia.election_date("2027 November Local Offices Candidate List") == "2027-11-02"
    assert virginia.election_date("2027 June Primary Candidate List") == "2027-06-15"
    page = ('<a href="x.xlsx">2027 November General Candidate List</a><a href="f.xlsx">2027 November Federal Candidate List</a>'
            '<a href="old.xlsx">2025 November Candidate List</a>')
    assert [d for d, _ in virginia.lists(page, TODAY)] == ["2027-11-02"]
    (c,) = virginia.parse([["title"], ["Locality", "Office Title", "District", "Candidate Name", "Campaign Email",
                                       "Campaign Phone", "Campaign Website"],
                           ["FAIRFAX COUNTY", "Member School Board", "Mason", "Lu Park", "lu@example.com", None, None]],
                          "2027-11-02", "u")
    assert (c["office"], c["jurisdiction"], c["website_url"]) == ("Member School Board, Mason", "Fairfax County", None), c

    nc = ('election_dt,county_name,contest_name,name_on_ballot,email,phone\n'
          '11/02/2027,WAKE,CITY OF RALEIGH MAYOR,SAM POE,sam@example.com,\n11/02/2027,WAKE,US SENATE,NO ONE,n@example.com,\n')
    assert [(c["full_name"], c["jurisdiction"], c["election_date"]) for c in northcarolina.parse(nc, "u")] == [
        ("Sam Poe", "Wake County", "2027-11-02")]

    assert kentucky.primary_date(2027) == "2027-05-18"
    ky = ("<p>Election: 2027 Primary Election</p><table><tr><td>First Name</td></tr></table><table>"
          "<tr><td>Name</td><td>POBox Address / Email</td><td>Office</td><td>District/Division</td><td>Party</td></tr>"
          "<tr><td>Kim Day</td><td>kim@example.com</td><td>Commonwealth's Attorney</td><td>17th</td><td>x</td></tr>"
          "<tr><td>Bo Ray</td><td>P.O. Box 9 Town, KY</td><td>Governor</td><td></td><td>x</td></tr></table>")
    assert [(c["full_name"], c["jurisdiction"], c["email"], c["election_date"]) for c in kentucky.parse(ky)] == [
        ("Kim Day", "Kentucky 17th District", "kim@example.com", "2027-05-18"),
        ("Bo Ray", "Kentucky", None, "2027-05-18")]

    # saving: a re-scrape never sends an empty value over a stored one, and every email keeps its source
    sent, real = [], sources.db.upsert
    sources.db.upsert = lambda table, rows, on_conflict: sent.extend(rows)
    try:
        sources.save([sources.candidate(full_name="A B", email="A@example.com", source_url="u1", election_date="2099-01-01"),
                      sources.candidate(full_name="C D", email="c@example.com", source_url="u2", election_date="2099-01-01",
                                        website_url="cd.com"),
                      sources.candidate(full_name="Old Race", email="o@example.com", election_date="2000-01-01")], 1)
    finally:
        sources.db.upsert = real
    assert [(r["email"], r["email_source"], r.get("website_url")) for r in sent] == [
        ("a@example.com", "u1", None), ("c@example.com", "u2", "cd.com")], sent
    assert all(None not in r.values() for r in sent), sent
    print("PASS")


if __name__ == "__main__":
    main()
