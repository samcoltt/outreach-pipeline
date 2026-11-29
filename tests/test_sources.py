"""Offline checks for the Illinois parsers and the email finder. Run: python -m tests.test_sources"""
from pipeline.enrich import is_campaign_site, is_listed_site
import io

import docx

from pipeline.sources import dane, fortworth, madison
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

MADISON = """<main><h2>2027 Candidate Filings</h2><h2>Mayor</h2>
<h3>Syed Abbas</h3><p>Declaration of Candidacy - filed</p>
<h3>Satya Rhodes-Conway</h3><p>Declaration of Non-candidacy - filed</p>
<h2>Madison Common Council</h2><h3>District 5</h3><h3>District 15</h3><h3>Ryan Koglin</h3><p>Campaign Finance Registration - filed</p>
<h2>2026 Candidate Filings</h2><h2>Mayor</h2><h3>Old Person</h3><p>Declaration of Candidacy - filed</p></main>"""

FORTWORTH = """<main><h1>2027 General Election District 6 Candidates</h1>
<h3>Dr. Jane Q. Public</h3><h4>Election Filings</h4><table><tr><td>Appointment of Campaign Treasurer <a href="/files/a.pdf">PDF</a></td><td>Jul. 13, 2026</td><td>2027 General Election</td></tr></table>
<h3>Dr. Jane Q. Public</h3><h4>Election Filings</h4><table><tr><td>Appointment of Campaign Treasurer <a href="/files/b.pdf">PDF</a></td><td>Nov. 17, 2025</td><td>2027 General Election</td></tr></table>
<h3>Check Back For Updates</h3></main>"""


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
    # A website named in an official list counts; social pages, government pages and junk don't.
    assert is_listed_site("www.votejane.com") and is_listed_site("https://janeforward3.org/about")
    for not_a_site in ["", None, "facebook.com/jane", "https://www.cityofx.gov/jane", "N/A", "jane@x.com"]:
        assert not is_listed_site(not_a_site), not_a_site
    rows = madison.parse(MADISON)
    assert [(r["full_name"], r["office"], r["jurisdiction"]) for r in rows] == [
        ("Syed Abbas", "Mayor", "City of Madison"), ("Ryan Koglin", "Alder", "Madison District 15")], rows

    rows = fortworth.parse(FORTWORTH, "https://www.fortworthtexas.gov/x/district-6-candidates-election-filings")
    assert [(r["full_name"], r["first_name"], r["jurisdiction"], r["filing_date"], r["source_url"]) for r in rows] == [
        ("Dr. Jane Q. Public", "Jane", "Fort Worth District 6", "2025-11-17", "https://www.fortworthtexas.gov/files/b.pdf")], rows

    doc = docx.Document()
    t = doc.add_table(rows=2, cols=2)
    t.cell(0, 0).text, t.cell(0, 1).text, t.cell(1, 0).text = "OFFICE", "CANDIDATE", "Sheriff"
    t.cell(1, 1).text = "Kalvin D. Barrett (I)\nDemocratic Party\nTown of Bristol\n\nJack W. Ordman\nDemocratic Party\nCity of Madison"
    buf = io.BytesIO()
    doc.save(buf)
    rows = dane.parse(buf.getvalue(), "u")
    assert [(r["full_name"], r["office"]) for r in rows] == [("Kalvin D. Barrett", "Sheriff"), ("Jack W. Ordman", "Sheriff")], rows

    from pipeline.sources import _allowed
    # elections.il.gov's robots.txt starts with a byte-order mark and says Disallow: / for everyone.
    assert not _allowed("https://elections.il.gov/CampaignDisclosure/CommitteeSearch.aspx")

    # A robots.txt the server can't serve means stay out, not "everything allowed".
    import httpx
    from pipeline import sources
    real = sources.httpx.get
    sources.httpx.get = lambda *a, **k: httpx.Response(503)
    try:
        assert not _allowed("https://robots-503.example/page")
    finally:
        sources.httpx.get = real

    print("PASS")


if __name__ == "__main__":
    main()
