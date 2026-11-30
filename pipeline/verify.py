"""Email verification: free checks first (format, MX lookup), then a Verifier: Reacher (self-hosted on this PC,
free, the default) or MillionVerifier (paid). Pick with VERIFIER=reacher | millionverifier in .env.

    python -m pipeline verify

Checks are spent only on contacts in the send_order view (officeholders still serving and
candidates in an upcoming election, email passed the free checks, not on do_not_contact), from the top
of the queue down, and only close to sending: at most VERIFY_AHEAD_DAYS worth of
drafts are kept verified, and an address older than 30 days is re-checked only once its sequence is
approved and about to be uploaded. test_run rows never reach the verifier. Checks also stop
at max_verifications_per_day and never once the credit balance hits 0. Invalid addresses are never
re-checked, and the database refuses to queue them. contacts.email is unique.

Reacher: one check at a time, REACHER_DELAY_SECONDS apart. The run stops if Reacher doesn't answer before its
first check, and the circuit breaker stops it after BREAKER unknown/unanswered checks in a row.
"""
import os
import re
from datetime import date, datetime, timedelta, timezone
from time import sleep

import dns.exception
import dns.resolver
import httpx

from pipeline import db
from pipeline.sources import now

FORMAT = re.compile(r"^[a-z0-9._%+'&=-]+@[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}$")
STALE_DAYS = 30
VERIFY_AHEAD_DAYS = 3  # keep this many days of drafts (x daily_draft_limit) verified and waiting
PRE_SEND = {"queued", "drafted", "approved"}  # an invalid address gets pulled back out of these
BREAKER = 5  # this many unknown/unanswered checks in a row stops the run (servers likely pushing back on our IP)
SOFT_MX = ("yahoodns.net", "olc.protection.outlook.com")  # Yahoo/AOL/AT&T, Hotmail/Outlook/Live/MSN: unknown is normal


class Stop(Exception):
    """The verifier can't work right now (Reacher isn't running). The run stops before marking anything."""


class Verifier:
    """Provider interface. To switch providers, write another class with the same check()."""
    NAME = "verifier"

    def check(self, email: str) -> str | None:
        """Return valid | invalid | catch_all | unknown, or None to retry on a later run."""
        raise NotImplementedError

    def credits_left(self) -> int:
        """Paid checks still available on the account. Checked before every paid call."""
        return 10**9


class MillionVerifier(Verifier):
    NAME = "MillionVerifier"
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


class ReacherVerifier(Verifier):
    """Self-hosted check-if-email-exists, in Docker on this PC. Free: credits_left() is the base class's huge number.
    Checks run one at a time, `delay` seconds apart."""
    NAME = "Reacher"

    def __init__(self, url: str = "http://127.0.0.1:8080", delay: float = 3, client: httpx.Client | None = None):
        self.url, self.delay, self.http = url.rstrip("/"), delay, client or httpx.Client()
        self.checked = 0

    def check(self, email: str) -> str | None:
        if not self.checked:  # one quick request before the first check: is Reacher up at all?
            try:
                self.http.get(self.url + "/version", timeout=5).raise_for_status()
            except httpx.HTTPError:
                raise Stop(f"Reacher isn't running at {self.url}. Start Docker Desktop (and the Reacher container). "
                           "Nothing was checked.")
        else:
            sleep(self.delay)
        self.checked += 1
        self.expected_unknown = False
        try:
            r = self.http.post(self.url + "/v0/check_email", json={"to_email": email}, timeout=120)
            r.raise_for_status()
            return self.result(r.json())
        except httpx.ConnectError:  # Reacher itself went away mid-run (e.g. Docker crashed): not IP pushback
            raise Stop(f"Reacher stopped responding at {self.url} after {self.checked - 1} checks. Restart Docker Desktop. "
                       "Checks already done are saved.")
        except (httpx.HTTPError, ValueError, KeyError, AttributeError, TypeError):
            return None  # timeout, server error or malformed answer: retry on a later run

    def result(self, data: dict) -> str | None:
        reach, smtp, misc = data["is_reachable"], data.get("smtp") or {}, data.get("misc") or {}
        # Yahoo and Microsoft consumer mail (Chrome checks are off) answer "unknown" from a home IP as a matter of
        # course; those don't count toward the circuit breaker. Also catches AT&T/BellSouth, which Yahoo hosts.
        mx = " ".join((data.get("mx") or {}).get("records") or []).lower()
        self.expected_unknown = any(host in mx for host in SOFT_MX)
        if reach == "risky":
            if smtp.get("is_catch_all"):
                return "catch_all"
            return "invalid" if misc.get("is_disposable") or smtp.get("is_disabled") else "unknown"  # full inbox etc.
        return {"safe": "valid", "invalid": "invalid", "unknown": "unknown"}.get(reach)  # anything else: retry later


def provider() -> str:
    return (os.environ.get("VERIFIER") or "reacher").strip().lower()


def make_verifiers() -> tuple[Verifier | None, Verifier | None]:
    """(verifier, fallback) from .env and settings. The fallback asks MillionVerifier about Reacher's "unknown"
    answers only, when the reacher_fallback_millionverifier setting is true and a key is set."""
    key = os.environ.get("MILLIONVERIFIER_API_KEY")
    if provider() == "millionverifier":
        return (MillionVerifier(key) if key else None), None
    reacher = ReacherVerifier(os.environ.get("REACHER_URL") or "http://127.0.0.1:8080",
                              float(os.environ.get("REACHER_DELAY_SECONDS") or 3))
    on = bool(key) and db.get_setting("reacher_fallback_millionverifier") == "true"
    return reacher, (MillionVerifier(key) if on else None)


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


def free_pass(ids: list[int] | None = None) -> tuple[int, int]:
    """Run the free checks on every email not checked yet (or just these ids). Returns (passed, invalid). Costs nothing."""
    q = db.client().table("contacts").select("id, email, status").not_.is_("email", "null").is_("email_check", "null")
    todo = db.all_rows((q.in_("id", ids) if ids else q).eq("test_run", False).order("id"))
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
    """Who paid verification may be spent on: the send queue (the database's send_order view decides who and in what order)."""
    return db.client().table("send_order").select("id, email, status, verify_status, test_run, queue_rank")


def save(contact: dict, verify_status: str, by: str = "Free check"):
    """by: the tool that decided (Reacher, MillionVerifier, or Free check = format/MX). Shown on the Contacts page."""
    fields = {"verify_status": verify_status, "verified_at": now(), "verified_by": by}
    if verify_status == "invalid" and contact["status"] in PRE_SEND:
        fields["status"] = "new"
    db.update("contacts", fields, id=contact["id"])


def enabled() -> bool:
    """The verify_enabled switch (Settings). Read before every check, so switching it off stops a run mid-way."""
    return db.get_setting("verify_enabled", "true") == "true"


STOPPED = ("circuit breaker", "isn't running", "stopped responding")  # run summaries that mean: don't go on
CHUNK = 20  # "verify now" works in batches this size, so its remaining count stays current on the dashboard


def worker() -> str:
    """What `python -m pipeline verify` runs (every 30 min on the always-on PC, via verify_worker.bat).
    1. Nothing if verify_enabled is off, or another verify run (on any computer) started in the last 2 hours
       and hasn't finished.
    2. "Verify now": if the verify_now setting is N > 0, check the top N unverified contacts of the send queue.
       This skips the verify-ahead limit and the daily cap (you asked for N), and counts N down as it goes.
    3. The normal run: keep VERIFY_AHEAD_DAYS of drafts verified, under the daily cap."""
    if not enabled():
        return "verify_enabled is off: nothing checked"
    recent = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    if (db.client().table("runs").select("id").eq("job", "verify").is_("finished_at", "null")
            .gte("started_at", recent).limit(1).execute().data):
        return "another verify run is still going: skipped"
    verifier, fallback = make_verifiers()
    free_pass()  # new emails join the send queue only after passing the free checks
    out, tried = [], set()
    while enabled() and (want := int(db.get_setting("verify_now") or 0)) > 0:
        rows = db.all_rows(eligible().eq("status", "new").is_("verified_at", "null").eq("test_run", False).order("queue_rank"))
        ids = [r["id"] for r in rows if r["id"] not in tried][:min(CHUNK, want)]
        if not ids:
            db.set_setting("verify_now", 0)
            out.append("verify now: nobody left to check")
            break
        tried.update(ids)
        summary = run(verifier, ids, fallback, cap=_used_today() + 2 * len(ids))  # x2: fallback checks count too
        db.set_setting("verify_now", max(int(db.get_setting("verify_now") or 0) - len(ids), 0))
        out.append(f"verify now: {summary}")
        if any(s in summary for s in STOPPED):
            return "\n".join(out)
    out.append(run(verifier, fallback=fallback))
    return "\n".join(out)


def run(verifier: Verifier | None = None, ids: list[int] | None = None, fallback: Verifier | None = None,
        cap: int | None = None) -> str:
    if verifier is None:
        verifier, fallback = make_verifiers()
    cap = int(db.get_setting("max_verifications_per_day", "200") or 0) if cap is None else cap
    used = _used_today()
    free_pass(ids)  # the send queue only holds emails that passed the free checks
    stale = (datetime.now(timezone.utc) - timedelta(days=STALE_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    only = lambda q: (q.in_("id", ids) if ids else q).order("queue_rank")  # top of the send queue first
    # About to be uploaded and the last check is old: check again (nothing else is ever paid for twice).
    again = db.all_rows(only(eligible().eq("status", "approved").or_(f"verified_at.is.null,verified_at.lt.{stale}")))
    ready = (eligible().in_("status", ["new", "drafted", "approved"]).in_("verify_status", ["valid", "catch_all"])
             .limit(1000).execute().data)
    room = max(VERIFY_AHEAD_DAYS * int(db.get_setting("daily_draft_limit") or 0) - len(ready), 0)
    if ids:
        room = len(ids)  # a hand-picked batch skips the verify-ahead limit (the daily cap still applies)
    first = db.all_rows(only(eligible().eq("status", "new").is_("verified_at", "null")))
    todo = again + first[:room]
    held = len(first) - len(first[:room])

    run_id = db.insert("runs", {"job": "verify", "summary": "running"})[0]["id"]
    n = {"invalid": 0, "paid": 0, "waiting": 0, "retry": 0, "fallback": 0}
    out_of_credits = False
    streak, tripped, off = 0, False, False  # unknown or unanswered results in a row; verify_enabled switched off
    name = verifier.NAME if verifier else "MillionVerifier"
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
            elif tripped or (off := off or not enabled()):
                n["waiting"] += 1
            elif verifier and used < cap and not out_of_credits and verifier.credits_left() > 0:
                status = verifier.check(c["email"])
                used += 1
                n["paid"] += 1
                if status not in (None, "unknown"):
                    streak = 0
                elif not getattr(verifier, "expected_unknown", False):
                    streak += 1
                tripped = streak >= BREAKER
                by = verifier.NAME
                if status == "unknown" and fallback and used < cap and fallback.credits_left() > 0:
                    second = fallback.check(c["email"])
                    used += 1
                    n["fallback"] += 1
                    if second:
                        status, by = second, fallback.NAME
                if status:
                    save(c, status, by)
                    n["invalid"] += status == "invalid"
                else:
                    n["retry"] += 1
            else:
                out_of_credits = out_of_credits or bool(verifier and used < cap)
                n["waiting"] += 1
        why = ("no MILLIONVERIFIER_API_KEY" if not verifier
               else f"circuit breaker: {BREAKER} unknown or unanswered checks in a row, so remote servers may be "
                    "pushing back on this IP" if tripped
               else "verify_enabled was switched off" if off
               else f"{name} credits used up" if out_of_credits else f"daily cap of {cap} reached")
        summary = ((f"Stopped by the {why}. " if tripped else "")
                   + f"{len(todo)} to check: {n['invalid']} invalid, {n['paid']} {name} checks"
                   + (f" ({n['fallback']} unknowns re-asked of MillionVerifier)" if n["fallback"] else "")
                   + f", {n['retry']} retry later"
                   + (f", {n['waiting']} passed free checks and wait ({why})" if n["waiting"] else "")
                   + (f", {held} held until closer to sending" if held else ""))
        db.update("runs", {"finished_at": now(), "ok": not tripped, "summary": summary}, id=run_id)
        return summary
    except Stop as e:  # Reacher down: before the first check nothing was marked; mid-run, finished checks are saved
        db.update("runs", {"finished_at": now(), "ok": False, "summary": str(e)}, id=run_id)
        return str(e)
    except Exception as e:
        db.update("runs", {"finished_at": now(), "ok": False, "summary": repr(e)[:500]}, id=run_id)
        raise
    finally:
        db.set_setting("verify_used_today", f"{date.today().isoformat()}:{used}")
