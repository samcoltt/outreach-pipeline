"""Will County Clerk: school board and regional office of education candidates, April 6, 2027.
Four bilingual PDFs; every page repeats a header and a disclaimer that we strip out."""
import io
import re

import pdfplumber

from pipeline.sources import cache_raw, candidate, get, tidy_name

PAGE = "https://www.willcountyclerk.gov/consolidatedelection/"
BASE = "https://assets01.aws.connect.clarityelections.com/Assets/Connect/RootPublish/will-il.connect.clarityelections.com/Elections/2027ConsolidatedElection/"
FILES = ["GradeSchool.pdf", "UnitSchool.pdf", "HighSchool.pdf", "ROE.pdf"]
ELECTION_DATE = "2027-04-06"
BOILERPLATE = re.compile(
    r"^(ELECCIONES|CONSOLIDATED ELECTION|\d+ DE ABRIL|APRIL \d+, 20\d\d|LISTA DE CANDIDATOS|CANDIDATE LIST|UNLESS OTHERWISE"
    r"|A MENOS QUE|GRADE SCHOOLS|UNIT SCHOOLS|HIGH SCHOOLS|ESCUELAS|REGIONAL OFFICE|OFICINA REGIONAL|This list contains"
    r"|the time of publication|incurred as a result|Esta lista|p.ginas eran|previo aviso|Updated / Actualizado|Page / P|No Candidate)", re.I)
NOISE = re.compile(r"liability|discrepanc|publication|publicaci|responsabilidad|aviso|omisiones|Will County Clerk|filed petitions", re.I)

SOURCE = {"state": "IL", "name": "Will County Clerk: 2027 school board candidates", "kind": "candidate_list",
          "url": PAGE, "parser": "will",
          "notes": "Candidate list PDFs (school districts + ROE only; municipal candidates file with each town). "
                   "Disclaimer: clerk assumes no liability for errors. No commercial-use limits found."}


def parse(text: str, url: str) -> list[dict]:
    lines = [l.strip() for l in text.splitlines() if l.strip() and not BOILERPLATE.match(l.strip()) and not NOISE.search(l)]
    races = [i for i in range(1, len(lines) - 1) if lines[i + 1].startswith("Vote For")]  # i = office line
    # District lines are ALL CAPS ("JOLIET PUB SCH DIST 86"); a district can hold several races in a row.
    is_district = lambda k: lines[k].isupper()
    out, district = [], None
    for n, i in enumerate(races):
        if is_district(i - 1):
            district = lines[i - 1]
        office = lines[i].split(" / ")[0].strip()
        office = "School Board Member" if office == "Board Member" else office
        nxt = races[n + 1] if n + 1 < len(races) else len(lines) + 1
        end = nxt - 1 if nxt <= len(lines) and is_district(nxt - 1) else min(nxt, len(lines))
        for name in lines[i + 2:end]:
            name = re.sub(r"\s+-\s+.*Township.*$", "", name)  # ROE lists add "- <Township> 34N Range 13E"
            name = re.sub(r"\s*\([A-Z]\)$", "", name)  # trailing marker like "(L)"
            out.append(candidate(full_name=tidy_name(name), office=office, jurisdiction=district.title(),
                                 state="IL", election_date=ELECTION_DATE, source_url=url))
    return out


def fetch() -> list[dict]:
    out = []
    for f in FILES:
        pdf = get(BASE + f).content
        cache_raw("will", f, pdf)
        with pdfplumber.open(io.BytesIO(pdf)) as doc:
            out += parse("\n".join(p.extract_text() or "" for p in doc.pages), BASE + f)
    return out
