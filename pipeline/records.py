"""Public-records email lookup, only for candidates checked and found to have NO campaign site.

    python -m pipeline records

Order: scrape -> website check (enrich) -> records -> verify. For each approved public-record source,
records are matched to contacts by name + jurisdiction + state, and an email is saved only if it is
written in the record (email_source = the record's URL). Each record file is read once (record_reads).
Reading handwritten records needs your Claude login, so on GitHub this step only updates statuses.

Candidates with no site and no email get status no_public_email: right away if their source has no
public-record source (Illinois, Wisconsin), or once that source's filing period has closed.
"""
import re
import shutil
from datetime import date

from pipeline import db
from pipeline.sources import first_name, fortworth_apps, last_name, now, source_row

RECORD_SOURCES = [fortworth_apps]  # approved sources only (Wisconsin skipped: Wis. Stat. 11.1304(11))
UNSURE = "CHECK THIS EMAIL against the record"


def unsure(contact: dict | None) -> bool:
    return ((contact or {}).get("notes") or "").startswith(UNSURE)


def norm(name: str, jurisdiction: str) -> tuple:
    letters = lambda s: re.sub(r"[^a-z]", "", s.lower())
    return letters(first_name(name)), letters(last_name(name)), (jurisdiction or "").strip().lower()


def lookup(mod, contacts: list[dict], can_read: bool) -> tuple[int, int, int]:
    """(matched, emails found, waiting to be read on Sam's computer)."""
    index = {norm(c["full_name"], c["jurisdiction"]): c for c in contacts}
    matched = found = waiting = 0
    for r in mod.records():
        c = index.get(norm(r["name"], r["jurisdiction"]))
        if not c:
            continue
        matched += 1
        seen = db.select("record_reads", url=r["pdf"])
        if seen:
            email, sure, note = seen[0]["email"], seen[0]["sure"], seen[0]["note"]
        elif not can_read:
            waiting += 1
            continue
        else:
            email, sure, note = mod.read_email(r["pdf"])
            db.upsert("record_reads", {"url": r["pdf"], "email": email, "sure": sure, "note": note}, on_conflict="url")
        if email and not db.select("contacts", email=email):  # emails are unique; never take another row's
            flag = "" if sure else f"{UNSURE}: read from handwriting, unsure. {note}"
            db.update("contacts", {"email": email, "email_source": r["pdf"], "status": "new",
                                   "notes": flag or None}, id=c["id"])
            found += 1
    return matched, found, waiting


def run() -> str:
    run_id = db.insert("runs", {"job": "records", "summary": "running"})[0]["id"]
    try:
        can_read = bool(shutil.which("claude"))
        parsers = {s["id"]: s["parser"] for s in db.select("sources")}
        todo = db.all_rows(db.client().table("contacts").select("*").eq("contact_type", "candidate")
                           .eq("has_good_website", False).is_("email", "null")
                           .in_("status", ["new", "no_public_email"]).order("id"))
        notes, open_sources = [], set()
        for mod in RECORD_SOURCES:
            src = source_row(mod)
            mine = [c for c in todo if parsers.get(c["source_id"]) == mod.CONTACT_SOURCE]
            if date.today().isoformat() <= mod.FILING_CLOSES:
                open_sources.add(mod.CONTACT_SOURCE)
            if not mine:
                continue
            try:
                matched, found, waiting = lookup(mod, mine, can_read)
                db.update("sources", {"last_run_at": now(), "last_count": found, "last_error": None}, id=src["id"])
                notes.append(f"{mod.SOURCE['parser']}: {matched} matched, {found} emails"
                             + (f", {waiting} waiting to be read on your computer" if waiting else ""))
            except Exception as e:
                db.update("sources", {"last_run_at": now(), "last_error": repr(e)[:500]}, id=src["id"])
                notes.append(f"{mod.SOURCE['parser']}: FAILED {e!r}"[:200])
        # Still no email: no_public_email, unless a public-record source for them is still filling in.
        left = db.all_rows(db.client().table("contacts").select("id, source_id").eq("contact_type", "candidate")
                           .eq("has_good_website", False).is_("email", "null").eq("status", "new").order("id"))
        marked = [c["id"] for c in left if parsers.get(c["source_id"]) not in open_sources]
        for i in range(0, len(marked), 200):
            db.client().table("contacts").update({"status": "no_public_email"}).in_("id", marked[i:i + 200]).execute()
        summary = "; ".join(notes + [f"{len(marked)} marked no_public_email"])
        db.update("runs", {"finished_at": now(), "ok": not any("FAILED" in n for n in notes), "summary": summary[:1000]}, id=run_id)
        return summary
    except Exception as e:
        db.update("runs", {"finished_at": now(), "ok": False, "summary": repr(e)[:500]}, id=run_id)
        raise
