"""Verification checks against your real Supabase (fake verifiers and a mocked Reacher, so nothing real is checked
and no credits are spent). Run: python -m tests.test_verify"""
import json

import httpx

from pipeline import db, verify


class FakeVerifier(verify.Verifier):
    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {"good@gmail.com": "valid", "catchall@gmail.com": "catch_all"}

    def check(self, email):
        self.calls.append(email)
        return self.answers.get(email)


def reacher(answer, up=True):
    """A ReacherVerifier talking to a mocked server. answer(email) -> response JSON (or an Exception to raise)."""
    calls = []

    def handler(request):
        if request.url.path == "/version":
            if not up:
                raise httpx.ConnectError("refused")
            return httpx.Response(200, json={"version": "test"})
        email = json.loads(request.content)["to_email"]
        calls.append(email)
        got = answer(email)
        if isinstance(got, Exception):
            raise got
        return httpx.Response(200, json=got) if isinstance(got, dict) else httpx.Response(200, text=got)

    v = verify.ReacherVerifier("http://reacher.test", delay=3, client=httpx.Client(transport=httpx.MockTransport(handler)))
    v.calls = calls
    return v


def reply(reach, smtp=None, misc=None):
    return {"is_reachable": reach, "smtp": smtp or {}, "misc": misc or {}, "mx": {}, "syntax": {}}


def reacher_unit_checks():
    cases = [
        (reply("safe"), "valid"),
        (reply("invalid"), "invalid"),
        (reply("risky", smtp={"is_catch_all": True}), "catch_all"),
        (reply("risky", misc={"is_disposable": True}), "invalid"),
        (reply("risky", smtp={"is_disabled": True}), "invalid"),
        (reply("risky", smtp={"has_full_inbox": True}), "unknown"),
        (reply("unknown"), "unknown"),
        ({"no": "is_reachable"}, None),
        ("not json", None),
        (httpx.ReadTimeout("slow"), None),
    ]
    slept = []
    verify.sleep, real_sleep = slept.append, verify.sleep
    try:
        for i, (answer, want) in enumerate(cases):
            got = reacher(lambda e: answer).check(f"case{i}@gmail.com")
            assert got == want, (i, answer, got, want)
        def http_500(request):
            return httpx.Response(500) if request.url.path != "/version" else httpx.Response(200, json={})
        v = verify.ReacherVerifier("http://reacher.test", client=httpx.Client(transport=httpx.MockTransport(http_500)))
        assert v.check("x@gmail.com") is None, "HTTP error -> retry later"
        v = reacher(lambda e: reply("safe"))
        v.check("first@gmail.com")
        v.http = httpx.Client(transport=httpx.MockTransport(lambda r: (_ for _ in ()).throw(httpx.ConnectError("gone"))))
        try:
            v.check("second@gmail.com")
            raise AssertionError("Reacher going away mid-run must stop the run, not count as unknown")
        except verify.Stop as e:
            assert "stopped responding" in str(e), e
        print("Reacher answers map to valid / invalid / catch_all / unknown / retry later.")

        slept.clear()
        v = reacher(lambda e: reply("safe"))
        for e in ("a@gmail.com", "b@gmail.com", "c@gmail.com"):
            v.check(e)
        assert slept == [3, 3], slept  # between checks, not before the first
        print("Reacher waits REACHER_DELAY_SECONDS between checks.")
    finally:
        verify.sleep = real_sleep


def main():
    # These tests flip the real verify_enabled / verify_now settings, which a live worker reads mid-run.
    if db.client().table("runs").select("id").eq("job", "verify").is_("finished_at", "null").limit(1).execute().data:
        raise SystemExit("A verify run is going (or one crashed and is stuck on 'running'). Run these tests when it's done.")
    verify._mx.update({"gmail.com": True, "no-mail-here.invalid": False, "dns-down.example": None})
    assert verify.free_check("bad address@gmail.com") == "invalid"
    assert verify.free_check("x@no-mail-here.invalid") == "invalid"
    assert verify.free_check("x@dns-down.example") == "retry"
    assert verify.free_check("good@gmail.com") == "pass"
    assert verify.free_check("rep.o'connor@gmail.com") == "pass", "apostrophes are legal in addresses"
    assert verify.MillionVerifier.RESULTS["disposable"] == "invalid"
    print("Free checks work.")
    reacher_unit_checks()

    emails = ["good@gmail.com", "catchall@gmail.com", "x@no-mail-here.invalid"]
    rows = db.insert("contacts", [{"full_name": f"Verify Test {i}", "contact_type": "candidate", "email": e,
                                   "election_date": "2099-04-06", "has_good_website": False} for i, e in enumerate(emails)])
    rows += db.insert("contacts", [{"full_name": "Has Site", "contact_type": "candidate", "email": "has-site@gmail.com",
                                    "has_good_website": True, "status": "skipped_has_site"}])
    rows += db.insert("contacts", [{"full_name": "Test Run Row", "contact_type": "candidate", "email": "test-run@gmail.com",
                                    "election_date": "2099-04-06", "has_good_website": False, "test_run": True}])
    old_cap, old_used = db.get_setting("max_verifications_per_day"), db.get_setting("verify_used_today")
    try:
        db.set_setting("verify_used_today", "")
        db.set_setting("max_verifications_per_day", "200")  # the real cap may be 0 (paused); restored below
        fake = FakeVerifier()
        ids = [r["id"] for r in rows]
        print(verify.run(verifier=fake, ids=ids))
        got = {r["email"]: r["verify_status"] for r in db.client().table("contacts").select("email, verify_status")
               .in_("email", emails).execute().data}
        assert got == {"good@gmail.com": "valid", "catchall@gmail.com": "catch_all", "x@no-mail-here.invalid": "invalid"}, got
        assert "x@no-mail-here.invalid" not in fake.calls, "free checks must run before paying"
        assert "has-site@gmail.com" not in fake.calls, "contacts with a campaign site are never verified"
        try:
            db.update("contacts", {"status": "drafted"}, email="has-site@gmail.com")
            raise AssertionError("a contact with a campaign site was drafted")
        except AssertionError:
            raise
        except Exception as e:
            assert "contacts_has_site_not_queued" in str(e), e
        assert "test-run@gmail.com" not in fake.calls, "test_run rows never cost credits"
        print("Contacts with a campaign site are never verified, and the database refuses to draft them.")

        try:
            db.update("contacts", {"status": "queued"}, email="x@no-mail-here.invalid")
            raise AssertionError("an invalid contact was queued")
        except AssertionError:
            raise
        except Exception as e:
            assert "contacts_invalid_not_queued" in str(e), e
        print("Database refuses to queue an invalid contact.")

        db.update("contacts", {"verified_at": None, "verify_status": "unverified"}, email="good@gmail.com")
        db.set_setting("max_verifications_per_day", "0")
        fake = FakeVerifier()
        assert "daily cap" in verify.run(verifier=fake, ids=ids) and not fake.calls, "cap must stop paid checks"
        print("Daily cap stops paid checks.")

        db.set_setting("max_verifications_per_day", "200")
        verify.sleep, real_sleep = (lambda s: None), verify.sleep
        try:
            more = db.insert("contacts", [{"full_name": f"Reacher Test {i}", "contact_type": "candidate",
                                           "email": f"reacher-test-{i}@gmail.com", "election_date": "2099-04-06"}
                                          for i in range(8)])
            rows += more
            fresh = [r["id"] for r in more]

            down = reacher(lambda e: reply("safe"), up=False)
            out = verify.run(verifier=down, ids=fresh[:2])
            assert "isn't running" in out and not down.calls, out
            assert {r["verify_status"] for r in db.client().table("contacts").select("verify_status")
                    .in_("id", fresh[:2]).execute().data} == {"unverified"}, "nothing is marked when Reacher is down"
            assert db.client().table("runs").select("ok").eq("job", "verify").order("id", desc=True).limit(1).execute().data[0]["ok"] is False
            print("Reacher not running: the run stops and marks nothing.")

            mv = FakeVerifier({"reacher-test-0@gmail.com": "valid"})
            mv.NAME = "MillionVerifier"
            v = reacher(lambda e: reply("unknown") if e.endswith("-0@gmail.com") else reply("safe"))
            out = verify.run(verifier=v, ids=fresh[:2], fallback=mv)
            assert mv.calls == ["reacher-test-0@gmail.com"], "only Reacher's unknowns go to MillionVerifier"
            got = {r["email"]: r["verify_status"] for r in db.client().table("contacts").select("email, verify_status")
                   .in_("id", fresh[:2]).execute().data}
            assert got == {"reacher-test-0@gmail.com": "valid", "reacher-test-1@gmail.com": "valid"}, got
            assert "1 unknowns re-asked" in out, out
            by = {r["email"]: r["verified_by"] for r in db.client().table("contacts").select("email, verified_by")
                  .in_("id", fresh[:2]).execute().data}
            assert by == {"reacher-test-0@gmail.com": "MillionVerifier", "reacher-test-1@gmail.com": "Reacher"}, by
            print("Reacher unknown -> MillionVerifier fallback works.")

            yahoo = reply("unknown")
            yahoo["mx"] = {"accepts_mail": True, "records": ["mta5.am0.yahoodns.net."]}
            v = reacher(lambda e: yahoo if e[-11:-10] in "234567" else reply("safe"))
            out = verify.run(verifier=v, ids=fresh[2:])
            assert len(v.calls) == 6 and "circuit breaker" not in out, ("Yahoo/Microsoft unknowns don't trip it", out)
            db.client().table("contacts").update({"verified_at": None, "verify_status": "unverified"}).in_("id", fresh[2:]).execute()

            v = reacher(lambda e: reply("unknown"))
            out = verify.run(verifier=v, ids=fresh[2:])
            assert len(v.calls) == verify.BREAKER and "circuit breaker" in out, (v.calls, out)
            assert db.client().table("runs").select("ok").eq("job", "verify").order("id", desc=True).limit(1).execute().data[0]["ok"] is False
            print(f"Circuit breaker stops the run after {verify.BREAKER} unknowns in a row.")

            # The worker and its switches, pointed at test rows only (so no real contact is touched).
            mine = db.insert("contacts", [{"full_name": f"Worker Test {i}", "contact_type": "candidate",
                                           "email": f"worker-test-{i}@gmail.com", "election_date": "2099-04-06"}
                                          for i in range(5)])
            rows += mine
            wids = [r["id"] for r in mine]
            real_eligible, real_make = verify.eligible, verify.make_verifiers
            fake = FakeVerifier({f"worker-test-{i}@gmail.com": "valid" for i in range(5)})
            verify.eligible = lambda: real_eligible().in_("id", wids)
            verify.make_verifiers = lambda: (fake, None)
            old_on, old_now = db.get_setting("verify_enabled"), db.get_setting("verify_now")
            try:
                db.set_setting("max_verifications_per_day", "0")  # "verify now" skips the daily cap
                db.set_setting("verify_enabled", "false")
                db.set_setting("verify_now", "3")
                assert "off" in verify.worker() and not fake.calls, "switched off: nothing checked"
                db.set_setting("verify_enabled", "true")
                out = verify.worker()
                assert len(fake.calls) == 3 and db.get_setting("verify_now") == "0", (fake.calls, out)
                print("Verify now checks N from the top of the queue, skips the daily cap, and counts down to 0.")

                calls = []
                class SwitchOff(verify.Verifier):  # switch verification off after the first check
                    def check(self, email):
                        calls.append(email)
                        db.set_setting("verify_enabled", "false")
                        return "valid"
                db.set_setting("max_verifications_per_day", "200")
                left = wids[3:]
                out = verify.run(verifier=SwitchOff(), ids=left)
                assert len(calls) == 1 and "switched off" in out, (calls, out)
                print("Switching verification off stops a run mid-way.")
            finally:
                verify.eligible, verify.make_verifiers = real_eligible, real_make
                db.set_setting("verify_enabled", old_on or "true")
                db.set_setting("verify_now", old_now or "0")
        finally:
            verify.sleep = real_sleep
    finally:
        for r in rows:
            db.delete("contacts", id=r["id"])
        db.set_setting("max_verifications_per_day", old_cap)
        db.set_setting("verify_used_today", old_used or "")
    print("PASS")


if __name__ == "__main__":
    main()
