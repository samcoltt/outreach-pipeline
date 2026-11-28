"""Chicago Board of Election Commissioners: alderperson and police district council candidates,
February 23, 2027 municipal election. Mayor, clerk and treasurer are skipped on purpose
(big campaigns with their own staff). The PDF's name changes with each update, so we find the newest."""
import io
import re

import httpx
import pdfplumber

from pipeline import db
from pipeline.sources import cache_raw, candidate, get, tidy_name

PAGE = "https://www.chicagoelections.gov/getting-ballot/candidates"
ELECTION_DATE = "2027-02-23"
LINE = re.compile(r"^(.+?) (Candidate|Challenged|Removed|Withdrawn)$")
KEEP = {"Candidate", "Challenged"}  # challenged = still on the list while the objection is heard

SOURCE = {"state": "IL", "name": "Chicago BOE: 2027 aldermanic + police council candidates", "kind": "candidate_list",
          "url": PAGE, "parser": "chicago",
          "notes": "Official candidate list PDF. No commercial-use limits found. Mayor/clerk/treasurer skipped."}


def latest_pdf(html: str) -> str:
    links = re.findall(r'href="([^"]*Candidate[ %20]+List_(\d{8})[^"]*\.pdf)"', html)
    if not links:
        raise RuntimeError("No 'Candidate List_YYYYMMDD.pdf' link on the Chicago candidates page; the page layout changed")
    return max(links, key=lambda m: m[1])[0].replace(" ", "%20")


def office_for(header: str) -> tuple[str, str] | None:
    if m := re.match(r"Alderperson, (\d+\w*) Ward", header):
        return "Alderperson", f"Chicago {m.group(1)} Ward"
    if m := re.match(r"Council Member, Chicago Police Department (\d+)\w* District", header):
        return "Police District Council Member", f"Chicago Police District {m.group(1)}"
    return None


def parse(text: str, url: str) -> list[dict]:
    lines = [l.strip() for l in text.splitlines() if l.strip()]
    out, office = [], None
    for i, line in enumerate(lines):
        if i + 1 < len(lines) and lines[i + 1].startswith("Vote for"):
            office = office_for(line)
        elif office and (m := LINE.match(line)) and m.group(2) in KEEP:
            out.append(candidate(full_name=tidy_name(m.group(1)), office=office[0], jurisdiction=office[1],
                                 state="IL", election_date=ELECTION_DATE, source_url=url))
    return out


def pdf_url() -> str:
    """Newest PDF from the candidates page. That page sits behind Cloudflare, which blocks automated
    clients at times; then we use the link saved in settings (the PDF host itself isn't blocked)."""
    try:
        url = latest_pdf(get(PAGE).text)
    except httpx.HTTPStatusError as e:
        if e.response.status_code != 403:
            raise
        url = db.get_setting("chicago_pdf_url")
        if not url:
            raise RuntimeError("chicagoelections.gov blocked the request (403). Open " + PAGE + " in your browser, "
                               "copy the newest 'Candidate List' PDF link, and paste it in Settings > Chicago pdf url")
        return url
    db.set_setting("chicago_pdf_url", url)
    return url


def fetch() -> list[dict]:
    url = pdf_url()
    pdf = get(url).content
    cache_raw("chicago", url.rsplit("/", 1)[-1].replace("%20", "_"), pdf)
    with pdfplumber.open(io.BytesIO(pdf)) as doc:
        text = "\n".join(p.extract_text() or "" for p in doc.pages)
    return parse(text, url)
