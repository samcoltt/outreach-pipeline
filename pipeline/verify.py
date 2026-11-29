"""Email verification: free checks first (format, MX lookup), then a paid Verifier (MillionVerifier).

    python -m pipeline verify

Paid credits are spent only on current officeholders still serving and candidates in an upcoming
election, whose email passed the free checks and who have no site of their own, and only close to sending
(officeholders first, in send priority order): at most VERIFY_AHEAD_DAYS worth of
drafts are kept verified, and an address older than 30 days is re-checked only once its sequence is
approved and about to be uploaded. test_run rows never reach the paid verifier. Paid checks also stop
at max_verifications_per_day and never once the credit balance hits 0. Invalid addresses are never
re-checked, and the database refuses to queue them. contacts.email is unique.
"""
import os
import re
from datetime import date, datetime, timedelta, timezone

import dns.exception
import dns.resolver
import httpx

from pipeline import db
from pipeline.sources import now

FORMAT = re.compile(r"^[a-z0-9._%+'&=-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$")
STALE_DAYS = 30
VERIFY_AHEAD_DAYS = 3  # keep this many days of drafts (x daily_draft_limit) verified and waiting
PRE_SEND = {"queued", "drafted", "approved"}  # an invalid address gets pulled back out of these


class Verifier:
    """Provider interface. To switch providers, write another class with the same check()."""

    def check(self, email: str) -> str | None:
        """Return valid | invalid | catch_all | unknown, or None to retry on a later run."""
        raise NotImplementedError

    def credits_left(self) -> int:
        """Paid checks still available on the account. Checked before every paid call."""
        return 10**9


class MillionVerifier(Verifier):
    URL = "https://api.millionverifier.com/api/v3/"  # docs: developer.millionverifier.com
    RESULTS = {"ok": "valid", "catch_all": "catch_all", "unknown": "unknown", "disposable": "invalid", "invalid": "invalid"}

    def __init__(self, key: str):
        self.key = key
        self.left = None  # unknown until asked; then kept current from each check's "credits" field

    def credits_left(self) -> int:
        if self.left is None:
            r = httpx.get(self.URL + "credits", params={"api": self.key}, timeout=30)
            r.raise_for_status()
            data = r.json()
            if data.get("error") or "credits" not in data:  # can't read the balance: don't spend blind
                raise RuntimeError(f"MillionVerifier credit check failed: {data}")
            self.left = int(data["credits"])
        return self.left

    def check(self, email: str) -> str | None:
        r = httpx.get(self.URL, params={"api": self.key, "email": email, "timeout": 20}, timeout=40)
        r.raise_for_status()
        data = r.json()
        if data.get("error"):  # bad key, no credits, blocked IP: stop the run instead of burning through
            raise RuntimeError(f"MillionVerifier: {data['error']}")
        if "credits" in data:
            self.left = int(data["credits"])
        else:
            self.left -= 1
        return self.RESULTS.get(data.get("result"))  # "error" or an unexpected value: retry later


_mx: dict[str, bool | None] = {}


def has_mx(domain: str) -> bool | None:
    """True = domain accepts mail, False = it can't, None = DNS didn't answer (retry later)."""
    if domain not in _mx:
        try:
            answers = dns.resolver.resolve(domain, "MX", lifetime=10)
            _mx[domain] = any(str(r.exchange).rstrip(".") for r in answers)  # a "null MX" (".") refuses mail
        except (dns.resolver.NXDOMAIN, dns.resolver.NoAnswer):
            _mx[domain] = False
        except (dns.exception.Timeout, dns.resolver.NoNameservers):
            _mx[domain] = None
    return _mx[domain]


def free_check(email: str) -> str:
    """'invalid', 'pass', or 'retry'. Costs nothing."""
    if not FORMAT.match(email):
        return "invalid"
    mx = has_mx(email.rsplit("@", 1)[1])
    return "retry" if mx is None else "pass" if mx else "invalid"


def _used_today() -> int:
    raw = db.get_setting("verify_used_today") or ""
    return int(raw.split(":")[1]) if raw.startswith(date.today().isoformat() + ":") else 0


def free_pass() -> tuple[int, int]:
    """Run the free checks on every email not checked yet. Returns (passed, invalid). Costs nothing."""
    todo = db.all_rows(db.client().table("contacts").select("id, email, status").not_.is_("email", "null")
                       .is_("email_check", "null").eq("test_run", False).order("id"))
    passed = invalid = 0
    for c in todo:
        result = free_check(c["email"])
        if result == "pass":
            db.update("contacts", {"email_check": "pass"}, id=c["id"])
            passed += 1
        elif result == "invalid":
            save(c, "invalid")
            db.update("contacts", {"email_check": "invalid"}, id=c["id"])
            invalid += 1
    return passed, invalid


def eligible():
    """Officeholders still serving and candidates in an upcoming election: who paid verification may be spent on."""
    today = date.today().isoformat()
    return (db.client().table("contacts").select("id, email, status, verify_status, test_run")
            .eq("test_run", False)
            .or_(f"and(contact_type.eq.candidate,election_date.gte.{today}),"
                 f"and(contact_type.eq.officeholder,term_end.gt.{today},or(next_election.is.null,next_election.gt.{today}))")
            .eq("has_good_website", False).neq("verify_status", "invalid").not_.is_("email", "null"))


def save(contact: dict, verify_status: str):
    fields = {"verify_status": verify_status, "verified_at": now()}
    if verify_status == "invalid" and contact["status"] in PRE_SEND:
        fields["status"] = "new"
    db.update("contacts", fields, id=contact["id"])


def run(verifier: Verifier | None = None, ids: list[int] | None = None) -> str:
    key = os.environ.get("MILLIONVERIFIER_API_KEY")
    verifier = verifier or (MillionVerifier(key) if key else None)
    cap = int(db.get_setting("max_verifications_per_day", "200") or 0)
    used = _used_today()
    if not ids:
        free_pass()
    stale = (datetime.now(timezone.utc) - timedelta(days=STALE_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    only = lambda q: ((q.in_("id", ids) if ids else q).order("contact_type", desc=True).order("next_election_year")
                      .order("jurisdiction_votes").order("election_date").order("id"))  # officeholders first, then priority
    # About to be uploaded and the last check is old: check again (nothing else is ever paid for twice).
    again = db.all_rows(only(eligible().eq("status", "approved").or_(f"verified_at.is.null,verified_at.lt.{stale}")))
    ready = (eligible().in_("status", ["new", "drafted", "approved"]).in_("verify_status", ["valid", "catch_all"])
             .limit(1000).execute().data)
    room = max(VERIFY_AHEAD_DAYS * int(db.get_setting("daily_draft_limit") or 0) - len(ready), 0)
    first = db.all_rows(only(eligible().eq("status", "new").is_("verified_at", "null")))
    todo = again + first[:room]
    held = len(first) - len(first[:room])

    run_id = db.insert("runs", {"job": "verify", "summary": "running"})[0]["id"]
    n = {"invalid": 0, "paid": 0, "waiting": 0, "retry": 0}
    out_of_credits = False
    try:
        for c in todo:
            if c["test_run"]:
                continue  # test rows never cost credits
            result = free_check(c["email"])
            if result == "invalid":
                save(c, "invalid")
                n["invalid"] += 1
            elif result == "retry":
                n["retry"] += 1
            elif verifier and used < cap and not out_of_credits and verifier.credits_left() > 0:
                status = verifier.check(c["email"])
                used += 1
                n["paid"] += 1
                if status:
                    save(c, status)
                    n["invalid"] += status == "invalid"
                else:
                    n["retry"] += 1
            else:
                out_of_credits = out_of_credits or bool(verifier and used < cap)
                n["waiting"] += 1
        why = ("no MILLIONVERIFIER_API_KEY" if not verifier else "MillionVerifier credits used up" if out_of_credits
               else f"daily cap of {cap} reached")
        summary = (f"{len(todo)} to check: {n['invalid']} invalid, {n['paid']} paid checks, {n['retry']} retry later"
                   + (f", {n['waiting']} passed free checks and wait ({why})" if n["waiting"] else "")
                   + (f", {held} held until closer to sending" if held else ""))
        db.update("runs", {"finished_at": now(), "ok": True, "summary": summary}, id=run_id)
        return summary
    except Exception as e:
        db.update("runs", {"finished_at": now(), "ok": False, "summary": repr(e)[:500]}, id=run_id)
        raise
    finally:
        db.set_setting("verify_used_today", f"{date.today().isoformat()}:{used}")
