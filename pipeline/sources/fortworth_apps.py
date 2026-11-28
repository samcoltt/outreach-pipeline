"""Fort Worth ballot applications (public record): the candidate's "Public email address" field.

Texas Election Code 141.031 asks candidates for "any available electronic mail address" for campaign
correspondence, and 141.035 makes the application public. Fort Worth posts each one as a PDF on the
candidate's office page (filing runs Jan 13 - Feb 12, 2027). The forms are handwritten scans, so
Claude (on Sam's Pro plan, locally) reads that one field. It's told to answer NONE rather than guess
any character; a misread address then fails verification, and only "valid" ones are ever emailed.
Home address, phone and the rest of the form are never stored.
"""
import io
import re
import tempfile
from pathlib import Path
from urllib.parse import urljoin

import pdfplumber
from bs4 import BeautifulSoup

from pipeline.sources import cache_raw, fortworth, get

SOURCE = {"state": "TX", "name": "Fort Worth ballot applications: public campaign email", "kind": "public_record",
          "url": fortworth.INDEX, "parser": "fortworth_apps",
          "notes": "Tex. Elec. Code 141.035: applications are public. Only the 'Public email address' field is read; "
                   "no commercial-use limit found. Read locally with Claude (handwritten scans)."}
CONTACT_SOURCE = "fortworth"     # whose contacts these records belong to
FILING_CLOSES = "2027-02-12"     # after this, anyone still without an email is no_public_email
EMAIL = re.compile(r"^[a-z0-9._%+'-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$")
PROMPT = """Read the image file at {path} with the Read tool. It is a scanned Texas "Application for a Place on the Ballot".
Find the handwritten entry in the field labeled "PUBLIC EMAIL ADDRESS (Optional)". Transcribe it exactly, in lowercase, no spaces.
Then on a second line write CONFIDENT if every character is clearly legible, or UNSURE if any character could be read two ways.
If the field is blank, write NONE. Do not correct spelling or make the address look more typical. Ignore all other fields."""


def applications(html: str, url: str) -> list[dict]:
    """[{name, office, jurisdiction, pdf}] for each ballot application linked on one office page."""
    office, jurisdiction = fortworth.race(url)
    main = BeautifulSoup(html, "html.parser").find("main") or BeautifulSoup(html, "html.parser")
    out = []
    for a in main.find_all("a", href=True):
        label = (a.find_parent("tr") or a).get_text(" ") + " " + a["href"]  # form name is in the row or the link
        if not re.search(r"application", label, re.I) or not a["href"].lower().endswith(".pdf"):
            continue
        name = next((h.get_text(" ", strip=True) for h in a.find_all_previous(["h3", "h4"])
                     if h.get_text(strip=True) not in fortworth.NOT_NAMES), None)
        if name:
            out.append({"name": name, "office": office, "jurisdiction": jurisdiction, "pdf": urljoin(url, a["href"])})
    return out


def records() -> list[dict]:
    out = []
    for url in fortworth.office_pages(get(fortworth.INDEX).text):
        out += applications(get(url).text, url)
    return out


def read_email(pdf_url: str) -> tuple[str | None, bool, str]:
    """Download the application and have Claude read just the email field.
    Returns (email or None if blank/unreadable, sure, Claude's note on anything unclear)."""
    from pipeline.writer import claude  # needs your Claude login, so only on your computer
    data = get(pdf_url).content
    cache_raw("fortworth_apps", pdf_url.rsplit("/", 1)[1], data)
    with tempfile.TemporaryDirectory() as d:
        png = Path(d) / "application.png"
        with pdfplumber.open(io.BytesIO(data)) as doc:
            doc.pages[0].to_image(resolution=200).save(png)
        return parse_answer(claude(PROMPT.format(path=png), tools="Read"))


def parse_answer(text: str) -> tuple[str | None, bool, str]:
    lines = [line.strip() for line in text.strip().splitlines()]
    email = (lines[0] if lines else "").strip(".").replace(" ", "").lower()
    sure = len(lines) > 1 and lines[1].upper().startswith("CONFIDENT")
    note = " ".join(line for line in lines[2:] if line)[:500]
    return (email, sure, note) if EMAIL.match(email) else (None, False, note)
