"""Verification checks against your real Supabase (uses a fake paid verifier, so no credits are spent).
Run: python -m tests.test_verify"""
from pipeline import db, verify


class FakeVerifier(verify.Verifier):
    def __init__(self):
        self.calls = []

    def check(self, email):
        self.calls.append(email)
        return {"good@gmail.com": "valid", "catchall@gmail.com": "catch_all"}.get(email)


def main():
    verify._mx.update({"gmail.com": True, "no-mail-here.invalid": False, "dns-down.example": None})
    assert verify.free_check("bad address@gmail.com") == "invalid"
    assert verify.free_check("x@no-mail-here.invalid") == "invalid"
    assert verify.free_check("x@dns-down.example") == "retry"
    assert verify.free_check("good@gmail.com") == "pass"
    assert verify.free_check("rep.o'connor@gmail.com") == "pass", "apostrophes are legal in addresses"
    assert verify.MillionVerifier.RESULTS["disposable"] == "invalid"
    print("Free checks work.")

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
    finally:
        for r in rows:
            db.delete("contacts", id=r["id"])
        db.set_setting("max_verifications_per_day", old_cap)
        db.set_setting("verify_used_today", old_used or "")
    print("PASS")


if __name__ == "__main__":
    main()
