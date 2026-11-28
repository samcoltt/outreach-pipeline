"""Offline checks for the Illinois parsers and the email finder. Run: python -m tests.test_sources"""
from pipeline.enrich import is_campaign_site, pick_email
from pipeline.sources import chicago, cook, dupage, first_name, kane, tidy_name, will

CHICAGO = """Mayor
Vote for One
BRANDON JOHNSON Challenged
Alderperson, 19th Ward
Vote for One
ERIN HEALY ROSS Candidate
2201 W. 91st Street Chicago 60643
JILLIAN ROBINSON Removed
Council Member, Chicago Police Department 3rd District
Vote for not more than Three
PATRICK J. GIBBONS II Challenged
Write-in N/A"""

DUPAGE = """Community Unit School District 200
Community Unit School District 200 Board of Education Member Vote for 3
Erik Hjerpe 0N644 Alta Ln Winfield, IL 60190 11/16/2026 8:00:00AM
School District 45
School District 45 Board of Education Member - Vote for 1
Unexpired 2 Year Term
Carol Klamecki 518 N Harvard Ave Villa Park, IL 60181 11/20/2026 9:00:00AM"""

WILL = """CONSOLIDATED ELECTION
CHANEY-MONGE SCH DIST 88
Board Member / Miembro de la Junta Directiva
Vote For: 3 / Vote Por: 3 Term / Mandato: 4
Charles H Methvin II
Michelle Godinez
without notice, and assumes no liability for damages incurred as a result of errors, omissions or discrepancies.
Page / P�gina 2 of 12
JOLIET PUB SCH DIST 86
Board of School Inspectors (East Side) / Miembro
Vote For: 2 / Vote Por: 2
Jesse M Smith
Board of School Inspectors (At Large) / Miembro
Vote For: 1 / Vote Por: 1
Sandra Aguirre (L)"""

KANE = """<table><tr><td><h2>CITY OF ELGIN</h2></td></tr>
<tr><td><p><b>CITY OF ELGIN
FOR MAYOR<br/>(Vote for ONE)</b></p></td></tr>
<tr><td><p><b><a href="/ElectionWebsite/en-US/Candidates/Details/35189">Rose Martinez</a></b></p></td></tr></table>"""


def main():
    rows = chicago.parse(CHICAGO, "u")
    assert [(r["full_name"], r["jurisdiction"]) for r in rows] == [
        ("Erin Healy Ross", "Chicago 19th Ward"), ("Patrick J. Gibbons II", "Chicago Police District 3")], rows

    rows = dupage.parse(DUPAGE, "u")
    assert [(r["full_name"], r["office"], r["jurisdiction"], r["filing_date"]) for r in rows] == [
        ("Erik Hjerpe", "School Board Member", "Community Unit School District 200", "2026-11-16"),
        ("Carol Klamecki", "School Board Member", "School District 45", "2026-11-20")], rows
    assert all("Alta" not in str(r) for r in rows), "street addresses must not be stored"

    rows = will.parse(WILL, "u")
    assert [(r["full_name"], r["jurisdiction"]) for r in rows] == [
        ("Charles H Methvin II", "Chaney-Monge Sch Dist 88"), ("Michelle Godinez", "Chaney-Monge Sch Dist 88"),
        ("Jesse M Smith", "Joliet Pub Sch Dist 86"), ("Sandra Aguirre", "Joliet Pub Sch Dist 86")], rows

    rows = kane.parse(KANE, "u")
    assert [(r["full_name"], r["office"], r["jurisdiction"]) for r in rows] == [("Rose Martinez", "Mayor", "City Of Elgin")], rows

    assert cook.to_contact({"FullName": "Jo  Ann Lee", "FirstName": "Jo", "Office": "Board Member", "Status": "Withdrawn",
                            "Jurisdiction": "SD 62", "JurisdictionType": "Elementary School District"}) is None

    assert first_name('Elizabeth "Beth" Wendt') == "Beth" and tidy_name("MARY O'BRIEN-SMITH") == "Mary O'brien-Smith"

    # The email finder must only accept the person's own site and never someone else's address.
    assert is_campaign_site("https://www.electjanesmith.com/", "Jane Smith")
    assert not is_campaign_site("https://www.facebook.com/janesmith", "Jane Smith")
    assert not is_campaign_site("https://www.d62.org/board/smith", "Jane Smith")
    assert pick_email(["info@wix.com", "jane@electjanesmith.com"], "https://electjanesmith.com", "Jane Smith") == "jane@electjanesmith.com"
    assert pick_email(["logo@2x.png"], "https://electjanesmith.com", "Jane Smith") is None
    print("PASS")


if __name__ == "__main__":
    main()
