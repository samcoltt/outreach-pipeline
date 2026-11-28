"""Data sources. Each module here exposes:

    SOURCE   its row for the sources table (parser = module name)
    fetch()  returns a list of contact dicts, all with the same keys

run(name) does the shared work: polite HTTP, saving with dedupe, and the runs/sources bookkeeping.
"""
import time
from datetime import datetime, timezone
from importlib import import_module
from pathlib import Path
from urllib import robotparser
from urllib.parse import urlparse

import httpx

from pipeline import db

NAMES = ["openstates"]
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
        rp.parse(r.text.splitlines() if r.status_code == 200 else [])  # no robots.txt = allowed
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


def cache_raw(source: str, name: str, text: str):
    folder = CACHE / source / datetime.now().strftime("%Y-%m-%d")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")


def _count(source_id: int) -> int:
    return db.client().table("contacts").select("id", count="exact").eq("source_id", source_id).limit(1).execute().count or 0


def save(contacts: list[dict], source_id: int) -> int:
    """Dedupe on email, or on name + jurisdiction + state when there's no email. Returns rows saved.
    Only scraped fields are written, so status, verify_status and notes on existing rows are kept."""
    stamp = now()
    for c in contacts:
        c.update(source_id=source_id, scraped_at=stamp, email=(c.get("email") or "").strip().lower() or None)

    by_email = list({c["email"]: c for c in contacts if c["email"]}.values())
    if by_email:
        db.upsert("contacts", by_email, on_conflict="email")

    no_email = [c for c in contacts if not c["email"]]
    if no_email:
        existing = {(r["full_name"], r["jurisdiction"], r["state"]): r["id"] for r in
                    db.client().table("contacts").select("id, full_name, jurisdiction, state")
                    .is_("email", "null").eq("source_id", source_id).execute().data}
        for c in no_email:
            key = (c["full_name"], c["jurisdiction"], c["state"])
            if key in existing:
                db.update("contacts", c, id=existing[key])
            else:
                existing[key] = db.insert("contacts", c)[0]["id"]
    return len(by_email) + len(no_email)


def source_row(mod) -> dict:
    rows = db.select("sources", parser=mod.SOURCE["parser"])
    return rows[0] if rows else db.insert("sources", mod.SOURCE)[0]


def run(name: str) -> str:
    if name not in NAMES:
        raise ValueError(f"Unknown source '{name}'. Known: {', '.join(NAMES)}")
    mod = import_module(f"pipeline.sources.{name}")
    src = source_row(mod)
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
