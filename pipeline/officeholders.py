"""Current officeholders: certified winners of 2023-2025 elections, emails from the official candidate lists.

    python -m pipeline officeholders            # NC, WA, VA, LA
    python -m pipeline officeholders --state NC

A person is saved only when (1) the state's official candidate list has their personal or campaign email
(government addresses are skipped), (2) the state's certified results show them winning, and (3) their
term hasn't ended and their seat hasn't been on the ballot again since. Emails are never guessed and no
campaign website is ever read. Downloads go through sources.get (robots.txt, 2 seconds per host) and are cached.

Terms: NC and WA publish each race's term length. VA and LA don't, so a per-office table is used; when it
doesn't know (towns, judges, unexpired terms) next_election stays empty (never shown to the writer) and
term_end assumes the shortest likely term (2 years).
"""
import csv
import io
import json
import re
import zipfile
from collections import Counter
from datetime import date, timedelta
from email.utils import parsedate_to_datetime
from urllib.parse import urlparse

import httpx
import openpyxl
from bs4 import BeautifulSoup

from pipeline import db
from pipeline.sources import FEDERAL, USER_AGENT, _allowed, _wait_turn, cache_raw, candidate, get, louisiana, northcarolina, now, save, tidy_name, virginia

WRITE_IN = re.compile(r"write[- ]?in|^over ?votes|^under ?votes", re.I)
GOV = re.compile(r"\.(gov|mil|edu|us)$|gov|cityof|townof|countyof|villageof|parish|k12|schools|^co\.|^ci\.")


def norm(name: str) -> str:
    """'"Keith" Henry (REP)' -> 'keith henry'."""
    return " ".join(re.sub(r"[^a-z ]", " ", re.sub(r"\(.*?\)", "", name.lower())).split())


def gov_email(email: str) -> bool:
    return bool(GOV.search(email.rsplit("@", 1)[-1].lower()))


def term(state: str, won: date, years: int | None) -> tuple[date, date, date | None]:
    """(term_start, term_end, next_election). Unknown length: 2-year term_end, no next_election."""
    y = years or 2
    if state == "NC":  # NC local boards are sworn in at their December meeting
        start, end = date(won.year, 12, 1), date(won.year + y, 12, 1)
    else:
        start, end = date(won.year + 1, 1, 1), date(won.year + y, 12, 31)
    # ponytail: next election = same date N years on; only its year is used (priority and the writer)
    return start, end, (won.replace(year=won.year + years) if years else None)


def holder(*, full_name, office, jurisdiction, state, email, phone, list_url, won, years, votes, result_url,
           website=None) -> dict | None:
    """The contact row for a certified winner, or None if there's no usable email or they're no longer serving."""
    email = (email or "").strip().lower()
    if "@" not in email or gov_email(email):
        return None
    start, end, nxt = term(state, won, years)
    # Unknown length: if even a 2-year term would have been back on the ballot by now, they may be out of office.
    shortest = won.replace(year=won.year + (years or 2))
    if end <= date.today() or (nxt or shortest) <= date.today():
        return None
    c = candidate(full_name=full_name, office=office, jurisdiction=jurisdiction, state=state, contact_type="officeholder",
                  election_date=won.isoformat(), email=email, phone=phone or None, website_url=website or None,
                  source_url=list_url)
    c.update(term_start=start.isoformat(), term_end=end.isoformat(), next_election=nxt and nxt.isoformat(),
             jurisdiction_votes=votes, result_source=result_url)
    return c


def seat(name: str) -> str:
    """The race's seat number (its last number), e.g. 'District No. 2' -> '2'. Counties spell the rest differently."""
    nums = re.findall(r"\d+", name)
    return nums[-1] if nums else ""


def contests(entries) -> list[dict]:
    """entries: (race name, area, Counter of votes, seats). One race per seat number and shared candidate:
    a district crossing county lines is reported once per county, and the counties don't always spell
    its name the same way ('Rochester School District' vs 'ROCHESTER SCHOOL DISTRICT'). Votes are keyed
    by normalized name so every county's count lands on the same person."""
    out, index = [], {}  # (seat, person) -> race
    for name, area, votes, seats in entries:
        people = {norm(c) for c in votes if not WRITE_IN.search(c)}
        race = next((index[(seat(name), p)] for p in people if (seat(name), p) in index), None)
        if not race:
            race = {"name": name, "names": set(), "keys": [], "areas": [], "votes": Counter(), "seats": seats, "people": set()}
            out.append(race)
        race["names"].add(name)
        race["keys"].append((name, area))
        race["areas"].append(area)
        race["people"] |= people
        for c, v in votes.items():
            race["votes"][norm(c)] += v
        for p in people:
            index[(seat(name), p)] = race
    return out


def winners(votes: Counter, seats: int) -> set[str]:
    """Top `seats` vote-getters. A tie at the cut-off means nobody at that count is called a winner."""
    ranked = [(n, v) for n, v in votes.most_common() if not WRITE_IN.search(n)]
    won = ranked[:seats]
    if len(ranked) > seats and ranked[seats][1] == ranked[seats - 1][1]:
        won = [x for x in won if x[1] != ranked[seats][1]]
    return {norm(n) for n, v in won if v > 0}


def per_seat(o: dict) -> int:
    return sum(v for n, v in o["votes"].items() if not WRITE_IN.search(n)) // max(o["seats"], 1)


# ---------- North Carolina: NCSBE candidate lists + county-canvassed precinct results ----------

NC_RESULTS = "https://dl.ncsbe.gov/ENRS/{d:%Y_%m_%d}/results_pct_{d:%Y%m%d}.zip"
NC_PRIMARIES = {"2024-03-05", "2024-05-14"}  # statewide partisan primaries: winning one doesn't put you in office
NC_PLACE = re.compile(r"^((?:CITY|TOWN|VILLAGE) OF .+?)(?: TOWN| CITY| VILLAGE)? (?:MAYOR|COUNCIL|COMMISSION|ALDERM|BOARD|TRUSTEE|SELECT|AT[- ]LARGE|WARD|DISTRICT|SEAT)")


def nc_results(day: date) -> tuple[str, list] | None:
    url = NC_RESULTS.format(d=day)
    try:
        r = get(url)
    except httpx.HTTPStatusError:
        print(f"NC {day}: no results file, skipped")
        return None
    # The file is replaced at the county canvass (7 days after a municipal election, 10 after a general); an older copy is election night.
    if parsedate_to_datetime(r.headers["last-modified"]).date() < day + timedelta(days=7):
        print(f"NC {day}: results file predates the canvass, skipped")
        return None
    cache_raw("officeholders_nc", url.rsplit("/", 1)[1], r.content)
    z = zipfile.ZipFile(io.BytesIO(r.content))
    races: dict[tuple, list] = {}
    for row in csv.DictReader(io.StringIO(z.read(z.namelist()[0]).decode("utf-8", "replace")), delimiter="\t"):
        race = races.setdefault((row["Contest Name"], row["County"]), [Counter(), int(row["Vote For"] or 1)])
        race[0][row["Choice"]] += int(row["Total Votes"] or 0)
    return url, [(name, county, v, seats) for (name, county), (v, seats) in races.items()]


def nc() -> list[dict]:
    out = []
    for year in (2023, 2024, 2025):
        list_url = northcarolina.URL.format(year=year)
        data = get(list_url).content
        cache_raw("officeholders_nc", f"candidates_{year}.csv", data)
        rows = [r for r in csv.DictReader(io.StringIO(data.decode("cp1252"))) if not FEDERAL.search(r["contest_name"])]
        days = sorted({date(int(y), int(m), int(d)) for m, d, y in (r["election_dt"].split("/") for r in rows)
                       if f"{y}-{m}-{d}" not in NC_PRIMARIES})
        final: dict[tuple, tuple] = {}  # (contest, county) -> (day, url, race) at the LAST election it was on the ballot
        for day in days:
            got = nc_results(day)
            if not got:
                continue
            url, entries = got
            for race in contests(entries):
                for key in race["keys"]:
                    final[key] = (day, url, race)
        for r in rows:
            hit = final.get((r["contest_name"], r["county_name"]))
            if not hit or norm(r["name_on_ballot"]) not in winners(hit[2]["votes"], hit[2]["seats"]):
                continue
            day, url, race = hit
            place = NC_PLACE.match(r["contest_name"])
            c = holder(full_name=tidy_name(r["name_on_ballot"]), office=r["contest_name"].title().replace(" Of ", " of "),
                       jurisdiction=place[1].title().replace(" Of ", " of ") if place else f'{r["county_name"].title()} County', state="NC",
                       email=r["email"], phone=r["phone"], list_url=list_url, won=day,
                       years=int(r["term"]) if r["term"].isdigit() else None, votes=per_seat(race), result_url=url)
            if c:
                out.append(c)
    return out


# ---------- Washington: VoteWA candidate lists + SOS certified results ----------

WA_ELECTIONS = {"883": date(2023, 11, 7), "889": date(2024, 11, 5), "894": date(2025, 11, 4)}  # VoteWA ids, generals only
WA_RESULTS = "https://results.vote.wa.gov/results/{d:%Y%m%d}/export/{d:%Y%m%d}_AllCounties.csv"


def wa() -> list[dict]:
    from pipeline.sources import washington
    out = []
    for election, day in WA_ELECTIONS.items():
        url = WA_RESULTS.format(d=day)
        text = get(url).content.decode("utf-8-sig", "replace")
        cache_raw("officeholders_wa", url.rsplit("/", 1)[1], text)
        races: dict[tuple, Counter] = {}
        for row in csv.DictReader(io.StringIO(text)):
            races.setdefault((row["Race"], row["County"]), Counter())[row["Candidate"]] += int(row["Votes"] or 0)
        # ponytail: every WA race is treated as one seat (WA elects by numbered position); multi-seat races would undercount
        won: dict[str, list[dict]] = {}
        for race in contests((name, county, v, 1) for (name, county), v in races.items()):
            for person in winners(race["votes"], 1):
                won.setdefault(person, []).append(race)
        list_url = f"{washington.URL}?e={election}"
        for r in csv.DictReader(io.StringIO(washington.export(election))):
            if not r.get("Name") or FEDERAL.search(f'{r["District Type"]} {r["Race"]}'):
                continue
            words = set(norm(r["Race"]).split())  # the result's race name must contain the list's race words
            race = next((x for x in won.get(norm(r["Name"]), [])
                         if words <= {w for n in x["names"] for w in norm(n).split()}), None)
            if not race:
                continue
            generic = r["District"].lower() in ("", "county", "countywide")  # then the result's race name says which district
            place = f'{race["areas"][0]} County' if generic else r["District"]
            c = holder(full_name=r["Name"], office=race["name"] if generic else r["Race"], jurisdiction=place, state="WA", email=r.get("Email"),
                       phone=r.get("Phone"), list_url=list_url, won=day,
                       years=int(r["Term Length"]) if (r.get("Term Length") or "").isdigit() else None,
                       votes=per_seat(race), result_url=url)
            if c:
                out.append(c)
    return out


# ---------- Virginia: ELECT candidate lists + official results ----------
# 2025: ENR "Election Winners" file. 2023-2024: ELECT's historical elections database, through the
# GraphQL API behind historical.elections.virginia.gov (only contests ELECT has verified).

VA_ENR = "https://enr.elections.virginia.gov/results/public/api/elections/virginia/{slug}"
VA_CDN = "https://enr.elections.virginia.gov/cdn/results/{jur}/{blob}"
VA_HISTORY = "https://historical.elections.virginia.gov/api/graphql_pr"
VA_LISTS = "https://www.elections.virginia.gov/casting-a-ballot/previous-candidate-lists/"
VA_ELECTIONS = [  # (results, election day, candidate list pages)
    (2023, date(2023, 11, 7), ["2023-november-general-election---local-candidates/", "2023-november-general-election---ga-candidates/"]),
    (2024, date(2024, 11, 5), ["november-5-2024-general-election-local/"]),
    ("2025-November-General", date(2025, 11, 4), ["november-4-2025-gen-elect-local-offices/", "november-4-2025-gen-elect-house-of-del/"]),
]
VA_SEARCH = """query SearchContests($pagination: Pagination!, $filters: SearchFilters!) {
  search(pagination: $pagination, filters: $filters) {
    meta { totalPages }
    results { nSeats isSpecial verifiedAt event { startDate type { name } } division { displayName }
              candidates { displayName nVotes isWinner isWriteIn candidate { pseudocandidate } } } } }"""


def va_years(office: str) -> int | None:
    o = office.lower()
    if "house of delegates" in o:
        return 2
    if "clerk" in o:
        return 8
    if "town" in o or "unexpired" in o or "special" in o:
        return None  # town terms are 2 or 4 years; unexpired terms end whenever the old one would have
    return 4


def va_place(name: str) -> str:
    """A locality as the candidate lists write it: 'City of Norfolk - Ward 2' -> 'norfolk city'; '' for state districts."""
    head = name.split(" - ")[0].strip().lower()
    if m := re.match(r"city of (.+)", head):
        return f"{m[1]} city"
    return head if re.search(r"\b(county|city)$", head) else ""


def post_json(url: str, payload: dict) -> dict:
    """POST with the same manners as sources.get: robots.txt, 2 seconds per host, our User-Agent."""
    if not _allowed(url):
        raise PermissionError(f"robots.txt disallows {url}")
    _wait_turn(urlparse(url).netloc)
    r = httpx.post(url, json=payload, headers={"User-Agent": USER_AGENT}, timeout=120)
    r.raise_for_status()
    data = r.json()
    if data.get("errors"):
        raise RuntimeError(f"{url}: {data['errors'][:2]}")
    return data["data"]


def va_won_history(year: int) -> tuple[dict, str, int]:
    """{winner name: [(locality, votes per seat, special)]} for one year's general elections, the source,
    and how many contests were left out because ELECT hasn't verified them yet."""
    filters = {"global": {"years": {"from": year, "to": year}}, "contests": {"candidates": [], "divisions": [], "offices": []},
               "voterStats": False, "specialElectionsOnly": False, "stages": []}
    won, unverified, page, pages = {}, 0, 1, 1
    while page <= pages:
        data = post_json(VA_HISTORY, {"query": VA_SEARCH, "variables": {"pagination": {"page": page, "size": 100}, "filters": filters}})
        cache_raw("officeholders_va", f"history_{year}_p{page}.json", json.dumps(data))
        pages = data["search"]["meta"]["totalPages"]
        for c in data["search"]["results"]:
            if c["event"]["type"]["name"] != "General Election":
                continue
            if not c["verifiedAt"]:
                unverified += 1
                continue
            total = next((x["nVotes"] for x in c["candidates"] if (x["candidate"] or {}).get("pseudocandidate") == "TOTAL_VOTES"), 0)
            for x in c["candidates"]:
                if x["isWinner"] and not x["isWriteIn"] and not (x["candidate"] or {}).get("pseudocandidate"):
                    won.setdefault(norm(x["displayName"]), []).append(
                        (va_place(c["division"]["displayName"]), (total or 0) // max(c["nSeats"] or 1, 1), c["isSpecial"]))
        page += 1
    return won, f"{VA_HISTORY} (search {year}, verified contests)", unverified


def va_won_enr(slug: str) -> tuple[dict, str] | None:
    meta = get(VA_ENR.format(slug=slug)).json()
    if not meta.get("isOfficialResults"):
        print(f"VA {slug}: results not official yet, skipped")
        return None
    blobs = {r["reportName"]: r["blobName"] for c in meta["publicReportCategories"] for r in c["reports"]}
    files = {}
    for name in ("Election Winners", "Election Results"):
        url = VA_CDN.format(jur=meta["jurisdictionId"], blob=blobs[name])
        files[name] = (url, list(csv.DictReader(io.StringIO(get(url).content.decode("utf-8-sig")))))
        cache_raw("officeholders_va", f"{slug} {name}.csv", json.dumps(files[name][1]))
    totals, by_cand = Counter(), {}
    for r in files["Election Results"][1]:
        race = (r["OfficeId"], r["DistrictId"])
        totals[race] += int(r["TOTAL_VOTES"] or 0) // max(int(r["NumberOfSeats"] or 1), 1)
        by_cand[r["CandidateId"]] = race
    won = {}
    for w in files["Election Winners"][1]:
        won.setdefault(norm(w["BallotName"]), []).append(
            (w["Locality"].strip().lower(), totals[by_cand.get(w["CandidateId"])], False))
    return won, files["Election Winners"][0]


VA_COLUMNS = {"Locality Name": "Locality", "Name": "Candidate Name", "Email": "Campaign Email", "Phone": "Campaign Phone",
              "Campaign Day Time Phone": "Campaign Phone", "Website": "Campaign Website"}


def va_list(page: str) -> tuple[list, str]:
    """(rows, xlsx url) of one ELECT candidate list. The statewide lists get a 'Virginia' locality."""
    soup = BeautifulSoup(get(VA_LISTS + page).text, "html.parser")
    link = next(a["href"] for a in soup.find_all("a", href=True) if a["href"].lower().endswith(".xlsx"))
    link = link if link.startswith("http") else "https://www.elections.virginia.gov" + link
    data = get(link).content
    cache_raw("officeholders_va", link.rsplit("/", 1)[1], data)
    rows = [list(r) for r in openpyxl.load_workbook(io.BytesIO(data), read_only=True).active.iter_rows(values_only=True)]
    head = next(i for i, r in enumerate(rows) if "Candidate Name" in r or "Name" in r)
    rows[head] = [VA_COLUMNS.get(str(h).strip(), h) for h in rows[head]]  # each year names its columns differently
    if "Locality" not in rows[head]:
        rows = [r + ["Locality" if i == head else "Virginia"] for i, r in enumerate(rows)]
    return rows, link


def va() -> list[dict]:
    out = []
    for results, day, pages in VA_ELECTIONS:
        if isinstance(results, int):
            won, result_url, unverified = va_won_history(results)
            print(f"VA {results}: {unverified} general-election contests not verified by ELECT yet, left out")
        else:
            got = va_won_enr(results)
            if not got:
                continue
            won, result_url = got
        for page in pages:
            rows, link = va_list(page)
            head = next(r for r in rows if "Candidate Name" in r)
            special = set()  # filling the rest of someone else's term: length unknown
            if "Special Office Term Expiration Date" in head:
                i, n = head.index("Special Office Term Expiration Date"), head.index("Candidate Name")
                special = {norm(str(r[n] or "")) for r in rows if r is not head and r[i]}
            for c in virginia.parse(rows, day.isoformat(), link):
                n = norm(c["full_name"])
                hits = [(v, sp) for loc, v, sp in won.get(n, []) if not loc or loc == c["jurisdiction"].lower()]
                if not hits:
                    continue
                votes, was_special = hits[0]
                h = holder(full_name=c["full_name"], office=c["office"], jurisdiction=c["jurisdiction"], state="VA",
                           email=c["email"], phone=c["phone"], list_url=link, won=day,
                           years=None if n in special or was_special else va_years(c["office"]),
                           votes=votes or None, result_url=result_url, website=c["website_url"])
                if h:
                    out.append(h)
    return out


# ---------- Louisiana: SOS candidate exports + SOS official results ("Elected") ----------

LA_DATA = "https://voterportal.sos.la.gov/ElectionResults/ElectionResults/Data?blob="


def la_years(office: str) -> int | None:
    o = office.lower()
    if "unexpired" in o or re.search(r"\bjudge|\bjustice,|court|public service", o):
        return None
    return 6 if re.search("justice of the peace|constable", o) else 4


def la_elected(day: date) -> dict | None:
    """{parish code or 'multi': {winner name: votes per seat}} from the official SOS results for one election day."""
    folder = f"{day:%Y%m%d}/"
    dates = get(LA_DATA + "ElectionDates.htm").json()["Dates"]["Date"]
    if not any(d["ElectionDate"] == f"{day:%m/%d/%Y}" and d["ResultsOfficial"] == "1" for d in dates):
        print(f"LA {day}: results not official, skipped")
        return None
    try:
        listed = get(LA_DATA + folder + "ParishesInElection.htm").json()["ParishesInElection"]["Parish"]
    except httpx.HTTPStatusError:
        print(f"LA {day}: no results files, skipped")
        return None
    parishes = [p["ParishValue"] for p in (listed if isinstance(listed, list) else [listed])]
    elected = {p: {} for p in ["multi", *parishes]}
    for code, races_blob, votes_blob in [("multi", "RacesCandidates_Multiparish.htm", "Votes_Multiparish.htm")] + \
            [(p, f"RacesCandidates/ByParish_{p}.htm", f"VotesParish/Votes_{p}.htm") for p in parishes]:
        races = get(LA_DATA + folder + races_blob).json()["Races"].get("Race") or []
        votes = get(LA_DATA + folder + votes_blob).json()["Races"].get("Race") or []
        cache_raw("officeholders_la", f"{day:%Y%m%d}_{code}.json", json.dumps({"races": races, "votes": votes}))
        names = {ch["ID"]: ch["Desc"] for r in (races if isinstance(races, list) else [races])
                 for ch in (r["Choice"] if isinstance(r["Choice"], list) else [r["Choice"]])}
        seats = {r["ID"]: int(r.get("NumberToBeElected") or 1) for r in (races if isinstance(races, list) else [races])}
        for r in votes if isinstance(votes, list) else [votes]:
            choices = r["Choice"] if isinstance(r["Choice"], list) else [r["Choice"]]
            size = sum(int(ch["VoteTotal"] or 0) for ch in choices) // max(seats.get(r["ID"], 1), 1)
            for ch in choices:
                if ch.get("Outcome") == "Elected" and ch["ID"] in names:
                    elected[code][norm(names[ch["ID"]])] = size
    return elected


def la() -> list[dict]:
    menu = BeautifulSoup(get(louisiana.BASE).text, "html.parser").select("select#ElectionId option")
    elections = [(o["value"], o.get_text(strip=True)) for o in menu if o.get_text(strip=True)[-4:] in ("2023", "2024", "2025")]
    out = []
    for election, label in elections:
        m, d, y = label.split("/")
        day = date(int(y), int(m), int(d))
        elected = la_elected(day)
        if not elected:
            continue
        page = BeautifulSoup(get(f"{louisiana.BASE}/ParishCandidate/Index", params={"electionId": election}).text, "html.parser")
        for option in page.select("select option"):
            parish, name = option.get("value"), option.get_text(strip=True)
            code = name.rsplit(" - ", 1)[-1]
            if parish in (None, "", "0") or code not in elected:
                continue  # no local races in this parish that day
            r = get(f"{louisiana.BASE}/ParishCandidate/Export",
                    params={"electionId": election, "electionDate": label, "parishId": parish, "parishName": name})
            cache_raw("officeholders_la", f"candidates_{day:%Y%m%d}_{code}.csv", r.content)
            for c in louisiana.parse(r.content.decode("utf-8-sig", "replace"), str(r.url)):
                n = norm(c["full_name"])
                votes = elected[code].get(n) or elected["multi"].get(n)
                if votes is None:
                    continue  # lost, in a runoff, or unopposed (no certified vote count)
                h = holder(full_name=c["full_name"], office=c["office"], jurisdiction=c["jurisdiction"], state="LA",
                           email=c["email"], phone=c["phone"], list_url=c["source_url"], won=day,
                           years=la_years(c["office"]), votes=votes,
                           result_url=f"{LA_DATA}{day:%Y%m%d}/VotesParish/Votes_{code}.htm")
                if h:
                    out.append(h)
    return out


# ---------- the run ----------

STATES = {
    "NC": (nc, "NCSBE: certified winners 2023-2025", "https://www.ncsbe.gov/results-data/candidate-lists",
           "Emails from NCSBE candidate lists; winners from the canvassed results_pct files. No commercial-use limits found."),
    "WA": (wa, "VoteWA + SOS results: certified winners 2023-2025", "https://voter.votewa.gov/CandidateList.aspx",
           "RCW 42.56.070 bars agencies from giving out lists of individuals for commercial purposes; Sam chose to include WA."),
    "VA": (va, "Virginia ELECT: certified winners 2023-2025", "https://enr.elections.virginia.gov/results/public/virginia",
           "Emails from ELECT candidate lists; winners from ENR 'Election Winners' (2025) and ELECT's historical database, verified contests only (2023-24)."),
    "LA": (la, "Louisiana SOS: certified winners 2023-2025", "https://voterportal.sos.la.gov/graphical",
           "Winners = 'Elected' in official SOS results. Unopposed winners have no vote count and are left out."),
}


def newest(rows: list[dict]) -> list[dict]:
    """The same person re-elected keeps one row: their newest win, with that list's email."""
    best = {}
    for c in sorted(rows, key=lambda c: c["election_date"]):
        best[(norm(c["full_name"]), c["state"], c["jurisdiction"].lower())] = c
    return list(best.values())


def source_id(state: str) -> int:
    _, name, url, notes = STATES[state]
    parser = f"officeholders_{state.lower()}"
    rows = db.select("sources", parser=parser)
    return rows[0]["id"] if rows else db.insert("sources", {"state": state, "name": name, "kind": "officials_list", "url": url,
                                                           "parser": parser, "active": False, "notes": notes})[0]["id"]


def run(state: str) -> str:
    state = state.upper()
    fetch = STATES[state][0]
    sid = source_id(state)
    run_id = db.insert("runs", {"job": "officeholders", "summary": f"{state}: running"})[0]["id"]
    try:
        found = newest(fetch())
        saved = save(found, sid)
        summary = f"{state}: {saved} officeholders saved (certified winners, still serving, personal or campaign email)"
        db.update("sources", {"last_run_at": now(), "last_count": saved, "last_error": None}, id=sid)
        db.update("runs", {"finished_at": now(), "ok": True, "summary": summary}, id=run_id)
        return summary
    except Exception as e:
        db.update("sources", {"last_run_at": now(), "last_error": repr(e)[:500]}, id=sid)
        db.update("runs", {"finished_at": now(), "ok": False, "summary": f"{state}: {e!r}"[:500]}, id=run_id)
        raise
