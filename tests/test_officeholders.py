"""Offline checks for the officeholder loader and the officeholder writer rules.
Run: python -m tests.test_officeholders"""
from collections import Counter
from datetime import date

from pipeline import officeholders as o
from pipeline import writer


def main():
    assert o.norm('"Keith" Henry (REP)') == "keith henry"
    for gov in ("a@raleighnc.gov", "a@co.wake.nc.us", "a@cityofkent.org", "a@townofcary.org", "a@wcpss.k12.nc.us", "a@wakegov.com"):
        assert o.gov_email(gov), gov
    for own in ("jane@gmail.com", "info@electjanesmith.com", "pat@smith4council.org"):
        assert not o.gov_email(own), own

    # winners: top N, write-ins never win, a tie at the cut-off calls nobody at that count
    assert o.winners(Counter({"A": 10, "B": 8, "C": 3, "Write-In (Miscellaneous)": 50}), 2) == {"a", "b"}
    assert o.winners(Counter({"A": 10, "B": 5, "C": 5}), 2) == {"a"}
    assert o.winners(Counter({"A": 0}), 1) == set()

    # same-named races: one race across counties when they share a candidate, separate otherwise
    races = o.contests([("DISTRICT 1", "WAKE", Counter({"Ann Lee": 5, "Bo Ray": 3}), 1),
                        ("DISTRICT 1", "DURHAM", Counter({"Ann Lee": 1, "Bo Ray": 4}), 1),
                        ("DISTRICT 1", "PITT", Counter({"Cy Doe": 9}), 1)])
    assert sorted((r["areas"], dict(r["votes"])) for r in races) == [
        (["PITT"], {"cy doe": 9}), (["WAKE", "DURHAM"], {"ann lee": 6, "bo ray": 7})]
    # counties spelling a shared district differently: still one race (same seat number, same candidates)
    races = o.contests([("Rochester SD 401 Director, District No. 2", "Grays Harbor", Counter({"Ann Lee": 2, "Bo Ray": 1}), 1),
                        ("ROCHESTER SD 401 Director, District No. 2", "Lewis", Counter({"ANN LEE": 41, "Bo Ray": 50}), 1),
                        ("Rochester SD 401 Director, District No. 3", "Lewis", Counter({"Cy Doe": 9}), 1)])
    assert len(races) == 2 and o.winners(races[0]["votes"], 1) == {"bo ray"}, races
    assert o.NC_PLACE.match("TOWN OF FONTANA DAM TOWN COUNCIL")[1] == "TOWN OF FONTANA DAM"

    # terms: published length gives next_election; unknown length = 2-year end and no next_election
    assert o.term("WA", date(2025, 11, 4), 4) == (date(2026, 1, 1), date(2029, 12, 31), date(2029, 11, 4))
    assert o.term("VA", date(2025, 11, 4), None) == (date(2026, 1, 1), date(2027, 12, 31), None)
    assert o.va_years("Member, House of Delegates, 3") == 2 and o.va_years("Member Town Council (Town of X)") is None
    assert o.la_years("Justice of the Peace") == 6 and o.la_years("Mayor, City of Rayne") == 4

    kw = dict(full_name="Ann Lee", office="Mayor", jurisdiction="Town of X", state="NC", phone=None, list_url="u",
              votes=100, result_url="r")
    assert o.holder(email="ann@gmail.com", won=date(2025, 11, 4), years=2, **kw)["next_election"] == "2027-11-04"
    assert o.holder(email="ann@gmail.com", won=date(2024, 11, 5), years=2, **kw) is None  # seat was up in Nov 2026
    assert o.holder(email="mayor@townofx.gov", won=date(2025, 11, 4), years=4, **kw) is None  # government address
    assert o.holder(email="", won=date(2025, 11, 4), years=4, **kw) is None
    assert o.holder(email="ann@gmail.com", won=date(2024, 11, 5), years=None, **kw) is None  # maybe up in Nov 2026
    assert o.holder(email="ann@gmail.com", won=date(2025, 11, 4), years=None, **kw)["next_election"] is None
    assert o.va_place("City of Norfolk - Ward 2") == "norfolk city" and o.va_place("State Senate District 1") == ""

    # re-elected: one row, newest win and its email
    a = o.holder(email="old@gmail.com", won=date(2023, 11, 7), years=4, **kw)
    b = o.holder(email="new@gmail.com", won=date(2025, 11, 4), years=4, **kw)
    assert [c["email"] for c in o.newest([b, a])] == ["new@gmail.com"]

    # writer: officeholder facts, and no hint of government endorsement or public money
    f = writer.facts({"full_name": "Ann Lee", "contact_type": "officeholder", "office": "Mayor", "election_date": "2025-11-04",
                      "next_election": "2027-11-04", "has_good_website": False, "state": "NC"})
    assert f["Holds"] == "Mayor" and f["Seat is next on the ballot in"] == "2027" and f["State"] == "North Carolina"
    assert "Seat is next on the ballot in" not in writer.facts({"full_name": "A B", "contact_type": "officeholder"})
    for bad in ("It could come out of your office budget.", "Taxpayers would love it.", "The city endorses this."):
        assert writer.PUBLIC.search(bad), bad
    assert not writer.PUBLIC.search("A simple site where people in town can follow your work.")
    # we don't know who has a site: never say or imply they don't
    for bad in ("I noticed you don't have a website.", "Running without a site is hard.", "You have no website yet.",
                "I couldn't find your site.", "Since you haven't got a site,"):
        assert writer.NO_SITE.search(bad), bad
    for ok in ("Whether it's a new site or a better one, I can help.", "Techno sites are fun.", "Know someone who needs one?"):
        assert not writer.NO_SITE.search(ok), ok
    assert "Has a campaign website" not in f and "Has a personal or campaign website" not in f
    # Maryland: both results-page layouts (2024: no tbody, h4 "Vote for"; 2026: tbody, h3 district), several districts per office
    row = lambda name, won="": f'<tr><td><div>{name}{won}</div></td><td>D</td><td>1</td><td>5</td><td>x</td></tr>'
    check = '<img alt="Winner Selected" src="check.gif"/>'
    page = (f'<h1>Official 2024 Results</h1><h2>Member of the City Council</h2><h3>District 1</h3><h4>Vote for 1</h4>'
            f'<div><table>{row("Mark Parker", check)}{row("Al Smith")}<tr><td>Totals</td><td></td><td>2</td><td>10</td><td>x</td></tr></table></div>'
            f'<h3>District 2</h3><div><table><tbody>{row("Creade Brodie, Jr.", check)}</tbody></table></div>'
            f'<h2>Board of Education</h2><h4>Vote for up to 2</h4><div><table>{row("A B", check)}{row("C D", check)}</table></div>'
            f'<h2>U.S. Senator</h2><div><table>{row("Fed Eral", check)}</table></div>')
    real = o.get
    o.get = lambda url, **kw: type("R", (), {"text": page})()
    try:
        races = o.md_page("x")
        assert [(r[0], r[1], r[3]) for r in races] == [
            ("Member of the City Council, District 1", 1, {("mark", "parker")}),
            ("Member of the City Council, District 2", 1, {("creade", "brodie")}),
            ("Board of Education", 2, {("a", "b"), ("c", "d")})], races
        assert races[0][2] == 10
        o.get = lambda url, **kw: type("R", (), {"text": "<h1>Unofficial 2026 Results</h1>" + page})()
        assert o.md_page("x") == [], "unofficial results must be skipped"
    finally:
        o.get = real
    assert o.md_key("Creade Brodie, Jr.") == o.md_key("Creade Brodie Jr") == ("creade", "brodie")
    assert o.fl_years("State Representative", False) == 2 and o.fl_years("State Senator", False) == 4 and o.fl_years("State Senator", True) is None
    print("Maryland pages: winners per district, seats, totals; unofficial pages skipped. Florida term lengths.")
    print("officeholders: all checks pass")


if __name__ == "__main__":
    main()
