"""Data sources. Each module here exposes:

    SOURCE   its row for the sources table (parser = module name)
    fetch()  returns a list of contact dicts, all with the same keys

run(name) does the shared work: polite HTTP, saving with dedupe, and the runs/sources bookkeeping.
"""
import re
import string
import time
from datetime import date, datetime, timezone
from importlib import import_module
from pathlib import Path
from urllib import robotparser
from urllib.parse import urlparse

import httpx

from pipeline import db

NAMES = ["openstates", "cook", "chicago", "dupage", "will", "kane", "madison", "fortworth", "dane",
         "indiana", "washington", "louisiana", "virginia", "northcarolina", "kentucky"]
# Federal races are left out: we sell to local, county and state candidates.
FEDERAL = re.compile(r"\bU\.? ?S\.?\s|united states|\bpresident of the united|^federal\b|^congressional\b|\bcongress\b", re.I)
USER_AGENT = "Mozilla/5.0 (compatible; CapitalWebDesigns-research/1.0; +https://capitalwebdesigners.com/contact)"
CACHE = Path(__file__).resolve().parents[2] / "cache"
PER_HOST_GAP = 2.0  # seconds between requests to the same host (CLAUDE.md rule)

_last_hit: dict[str, float] = {}
_robots: dict[str, robotparser.RobotFileParser] = {}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _wait_turn(host: str):
    gap = _last_hit.get(host, 0) + PER_HOST_GAP - time.monotonic()
    if gap > 0:
        time.sleep(gap)
    _last_hit[host] = time.monotonic()


def _allowed(url: str) -> bool:
    p = urlparse(url)
    if p.netloc not in _robots:
        rp = robotparser.RobotFileParser()
        _wait_turn(p.netloc)
        r = httpx.get(f"{p.scheme}://{p.netloc}/robots.txt", headers={"User-Agent": USER_AGENT}, timeout=30, follow_redirects=True)
        if r.status_code in (401, 403, 429) or r.status_code >= 500:  # rules unreadable = stay out (RFC 9309)
            rp.disallow_all = True  # same rule as urllib's own RobotFileParser.read()
        else:  # strip a byte-order mark: it hides the first "User-agent" line and silently allows everything
            rp.parse(r.text.lstrip("\ufeff").splitlines() if r.status_code == 200 else [])  # no robots.txt = allowed
        _robots[p.netloc] = rp
    return _robots[p.netloc].can_fetch(USER_AGENT, url)


def get(url: str, headers: dict | None = None, **kw) -> httpx.Response:
    """GET that obeys robots.txt, waits 2s per host, and retries on 429/5xx."""
    if not _allowed(url):
        raise PermissionError(f"robots.txt disallows {url}")
    host = urlparse(url).netloc
    for attempt in range(5):
        _wait_turn(host)
        r = httpx.get(url, headers={"User-Agent": USER_AGENT, **(headers or {})}, timeout=60, follow_redirects=True, **kw)
        if r.status_code != 429 and r.status_code < 500:
            r.raise_for_status()
            return r
        retry_after = r.headers.get("retry-after", "")
        time.sleep(int(retry_after) if retry_after.isdigit() else 15 * (attempt + 1))
    r.raise_for_status()
    return r


def cache_raw(source: str, name: str, data: str | bytes):
    folder = CACHE / source / datetime.now().strftime("%Y-%m-%d")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_bytes(data if isinstance(data, bytes) else data.encode("utf-8"))


FIELDS = ("full_name", "first_name", "office", "jurisdiction", "state", "contact_type", "election_date",
          "filing_date", "email", "phone", "website_url", "source_url")
SUFFIXES = {"jr", "jr.", "sr", "sr.", "ii", "iii", "iv"}
TITLES = {"dr", "mr", "mrs", "ms", "rev", "hon", "judge"}


def first_name(full: str) -> str:
    """A quoted nickname wins ('Elizabeth "Beth" Wendt' -> Beth), else the first word."""
    nick = re.search(r'["“](.+?)["”]', full)
    if nick:
        return nick.group(1)
    words = [w for w in full.split() if w.lower().rstrip(".") not in TITLES]
    return (words or full.split())[0]


def last_name(full: str) -> str:
    words = [w for w in re.sub(r'["“].+?["”]', "", full).replace(",", " ").split() if w.lower() not in SUFFIXES]
    return words[-1] if words else full


def tidy_name(name: str) -> str:
    """'JEANETTE B TAYLOR' -> 'Jeanette B Taylor'. Leaves mixed-case names alone."""
    name = " ".join(name.split())
    if not name.isupper():
        return name
    return " ".join(w.upper() if w.lower() in {"ii", "iii", "iv"} else string.capwords(w.lower(), "-")
                    for w in name.split())


def candidate(**kw) -> dict:
    """A contact dict with every standard key, so bulk writes line up."""
    row = {k: kw.get(k) for k in FIELDS}
    row["contact_type"] = kw.get("contact_type", "candidate")
    row["first_name"] = row["first_name"] or first_name(row["full_name"])
    return row


def _count(source_id: int) -> int:
    return db.client().table("contacts").select("id", count="exact").eq("source_id", source_id).limit(1).execute().count or 0


def save(contacts: list[dict], source_id: int) -> int:
    """Dedupe on email, or on name + jurisdiction + state when there's no email. Returns rows saved.
    Only scraped fields are written, and empty values never overwrite stored ones, so status,
    verify_status, notes and anything enrichment found are kept."""
    stamp, today = now(), date.today().isoformat()
    # Candidates whose election has passed are never saved.
    contacts = [c for c in contacts if c.get("contact_type") != "candidate"
                or not c.get("election_date") or str(c["election_date"]) >= today]
    for c in contacts:
        email = (c.get("email") or "").strip().lower() or None
        c.update(source_id=source_id, scraped_at=stamp, email=email,
                 email_source=c.get("source_url") if email else None)  # every email keeps where it came from

    by_email = list({c["email"]: c for c in contacts if c["email"]}.values())
    # A bulk upsert writes every column it sends, so leave empty values out and send rows with the same columns together.
    shapes: dict[tuple, list[dict]] = {}
    for c in by_email:
        row = {k: v for k, v in c.items() if v is not None}
        shapes.setdefault(tuple(row), []).append(row)
    for rows in shapes.values():
        for i in range(0, len(rows), 500):
            db.upsert("contacts", rows[i:i + 500], on_conflict="email")

    no_email = list({(c["full_name"], c["jurisdiction"], c["state"]): c for c in contacts if not c["email"]}.values())
    if no_email:
        existing = {(r["full_name"], r["jurisdiction"], r["state"]): r for r in
                    db.all_rows(db.client().table("contacts").select("*").eq("source_id", source_id).order("id"))}
        new = []
        for c in no_email:
            old = existing.get((c["full_name"], c["jurisdiction"], c["state"]))
            if not old:
                new.append(c)
                continue
            changed = {k: v for k, v in c.items() if v is not None and k != "scraped_at" and str(old.get(k)) != str(v)}
            if changed:
                db.update("contacts", {**changed, "scraped_at": stamp}, id=old["id"])
        for i in range(0, len(new), 500):
            db.insert("contacts", new[i:i + 500])
    return len(by_email) + len(no_email)


def source_row(mod) -> dict:
    rows = db.select("sources", parser=mod.SOURCE["parser"])
    return rows[0] if rows else db.insert("sources", mod.SOURCE)[0]


def run(name: str, only_active: bool = False) -> str:
    if name.startswith("officeholders_"):  # Sources page "Run now" on a certified-winners source
        from pipeline import officeholders
        return officeholders.run(name.removeprefix("officeholders_"))
    if name not in NAMES:
        raise ValueError(f"Unknown source '{name}'. Known: {', '.join(NAMES)}")
    mod = import_module(f"pipeline.sources.{name}")
    src = source_row(mod)
    if only_active and not src["active"]:
        return f"{name}: skipped (inactive on the Sources page)"
    run_id = db.insert("runs", {"job": "scrape", "summary": f"{name}: running"})[0]["id"]
    try:
        before = _count(src["id"])
        contacts = mod.fetch()
        saved = save(contacts, src["id"])
        summary = f"{name}: {len(contacts)} fetched, {saved} saved, {_count(src['id']) - before} new"
        db.update("sources", {"last_run_at": now(), "last_count": len(contacts), "last_error": None}, id=src["id"])
        db.update("runs", {"finished_at": now(), "ok": True, "summary": summary}, id=run_id)
        return summary
    except Exception as e:
        db.update("sources", {"last_run_at": now(), "last_error": repr(e)[:500]}, id=src["id"])
        db.update("runs", {"finished_at": now(), "ok": False, "summary": f"{name}: {e!r}"[:500]}, id=run_id)
        raise
