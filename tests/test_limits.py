"""The two spending limits: Brave never past 999 searches in 31 days, MillionVerifier never past its credits.
Runs against your Supabase but sends no real searches or verifications. Run: python -m tests.test_limits"""
import json
from datetime import date, timedelta

from pipeline import db, enrich, verify


class FakeVerifier(verify.Verifier):
    def __init__(self, credits):
        self.left, self.calls = credits, []

    def credits_left(self):
        return self.left

    def check(self, email):
        self.calls.append(email)
        self.left -= 1
        return "valid"


def main():
    old = db.get_setting("brave_searches")
    try:
        today, old_day = date.today(), date.today() - timedelta(days=40)
        db.set_setting("brave_searches", json.dumps({old_day.isoformat(): 5000, today.isoformat(): 998}))
        enrich.reserve_search()  # search 999 is allowed; 40-day-old usage doesn't count
        try:
            enrich.reserve_search()
            raise AssertionError("search 1000 was allowed")
        except enrich.LimitReached:
            pass
        assert enrich.searches_used() == 999
        print("Brave stops at 999 searches in 31 days.")
        assert not enrich.month_spent({"X-RateLimit-Limit": "50, 0", "X-RateLimit-Remaining": "49, 0"}), "0 = no fixed quota"
        assert enrich.month_spent({"X-RateLimit-Limit": "1, 2000", "X-RateLimit-Remaining": "0, 0"})
        assert not enrich.month_spent({"X-RateLimit-Limit": "1, 2000", "X-RateLimit-Remaining": "0, 1500"})
    finally:
        db.set_setting("brave_searches", old or "{}")

    verify._mx["gmail.com"] = True
    emails = [f"limit-test-{i}@gmail.com" for i in range(3)]
    rows = db.insert("contacts", [{"full_name": f"Limit Test {i}", "contact_type": "candidate", "email": e, "election_date": "2099-04-06", "has_good_website": False}
                                  for i, e in enumerate(emails)])
    old_used, old_cap = db.get_setting("verify_used_today"), db.get_setting("max_verifications_per_day")
    try:
        db.set_setting("verify_used_today", "")
        db.set_setting("max_verifications_per_day", "200")  # the real cap may be 0 (paused); restored below
        fake = FakeVerifier(credits=2)
        summary = verify.run(verifier=fake, ids=[r["id"] for r in rows])
        assert len(fake.calls) == 2 and fake.left == 0 and "credits used up" in summary, (fake.calls, summary)
        print("MillionVerifier stops when credits hit 0:", summary)
    finally:
        for r in rows:
            db.delete("contacts", id=r["id"])
        db.set_setting("verify_used_today", old_used or "")
        db.set_setting("max_verifications_per_day", old_cap or "200")
    print("PASS")


if __name__ == "__main__":
    main()
