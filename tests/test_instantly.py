"""push + stats against a fake Instantly (no account needed) and your real Supabase. Run: python -m tests.test_instantly"""
import json
from datetime import date, datetime, timedelta, timezone

import httpx

from pipeline import db, instantly

calls = []
FOOTER = {"on": False}
LOADED = []  # leads for the recheck part
ROOM = {"n": None}  # uploads left on the Instantly plan; None = Instantly won't say
ACCOUNTS = [{"email": "good@send.com", "status": 1, "warmup_status": 1, "stat_warmup_score": 100, "daily_limit": 10},
            {"email": "spammy@send.com", "status": 1, "warmup_status": 1, "stat_warmup_score": 100, "daily_limit": 20},
            {"email": "sam@capitalwebdesigners.airmailprimary.com", "status": 1, "warmup_status": 1, "daily_limit": 10}]


class FakeVerifier:
    """Answers by name; only 5 credits, so the sixth person goes unchecked."""
    NAME, left = "Fake", 5

    def credits_left(self):
        return self.left

    def check(self, email):
        self.left -= 1
        return {"good": "valid", "bad": "invalid", "catch": "catch_all", "unk": "unknown", "none": None}[email.split("@")[0].split("-")[1]]


def fake(request: httpx.Request) -> httpx.Response:
    path, body = request.url.path.removeprefix("/api/v2"), json.loads(request.content or b"{}")
    calls.append((request.method, path, body))
    p = dict(request.url.params)
    if path == "/campaigns/camp-main":
        steps = [{"variants": [{"body": "{{body%d}}" % i + ("<br>{{accountSignature}}" if FOOTER["on"] else "")}]} for i in (1, 2, 3)]
        return httpx.Response(200, json={"id": "camp-main", "name": "Test campaign", "open_tracking": True, "stop_on_reply": True,
                                         "text_only": True, "sequences": [{"steps": steps}],
                                         "email_list": ["a@send.com", "sam@capitalwebdesigners.airmailprimary.com"]}) \
            if request.method == "GET" else httpx.Response(200, json={"id": "camp-main"})
    if path == "/block-lists-entries":
        return httpx.Response(200, json={"items": [{"bl_value": "blocked-domain.com", "is_domain": True}]}
                              if request.method == "GET" else {"id": "x"})
    if path == "/workspace-billing/plan-details" and ROOM["n"] is not None:
        return httpx.Response(200, json={"subscriptions": {"outreach": {"total_lead_limit": 1000, "current_lead_count": 1000 - ROOM["n"]}}})
    if path == "/accounts":
        return httpx.Response(200, json={"items": ACCOUNTS})
    if path == "/accounts/warmup-analytics":
        return httpx.Response(200, json={"email_date_data": {"spammy@send.com": {"2027-01-06": {"landed_inbox": 5, "landed_spam": 5}}}})
    if path.startswith("/accounts/") and request.method == "PATCH":
        return httpx.Response(200, json={})
    if path == "/leads":
        return httpx.Response(200, json={"id": "lead-a", "email": body["email"]})
    if path == "/emails" and p["email_type"] == "sent":
        return httpx.Response(200, json={"items": [
            {"id": "m1", "lead": "inst-a@gmail.com", "timestamp_email": "2026-11-20T15:00:00Z", "step": 0},
            {"id": "m2", "lead": "inst-a@gmail.com", "timestamp_email": "2026-11-23T15:00:00Z", "step": 1}]})
    if path == "/emails":
        return httpx.Response(200, json={"items": [{"id": "m3", "lead": "inst-a@gmail.com", "is_auto_reply": 0,
                                                    "timestamp_email": "2026-11-24T09:00:00Z", "content_preview": "Stop emailing me please"}]})
    if path == "/leads/list" and LOADED:
        return httpx.Response(200, json={"items": LOADED if body["campaign"] == "camp-main" else []})
    if path.startswith("/leads/lead-") and request.method == "DELETE":
        return httpx.Response(200, json={})
    if path == "/leads/list":
        return httpx.Response(200, json={"items": [{"id": "lead-a", "email": "inst-a@gmail.com", "status": 1}]})
    return httpx.Response(404, json={"error": path})


def main():
    instantly._http = httpx.Client(base_url=instantly.API, transport=httpx.MockTransport(fake))
    zones = [instantly.setting_key(k, z) for k in ("valid", "catch_all") for z in instantly.ZONES]
    keys = ["instantly_enabled", "instantly_stats_since", "kill_switch", "send_washington", "ramp_start", "ramp_last", *zones]
    old = {k: db.get_setting(k) for k in keys}
    fresh, stale = datetime.now(timezone.utc).isoformat(), (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    people = [("inst-a@gmail.com", fresh), ("inst-b@blocked-domain.com", fresh), ("inst-c@gmail.com", stale),
              ("inst-wa@gmail.com", fresh), ("inst-nc@gmail.com", fresh)]
    rows = db.insert("contacts", [{"full_name": f"Inst Test {i}", "first_name": "Inst", "contact_type": "candidate", "email": e,
                                   "verify_status": "valid", "verified_at": v, "status": "approved", "jurisdiction": "Testville",
                                   "state": "WA" if "-wa@" in e else "NC" if "-nc@" in e else "IL"}
                                  for i, (e, v) in enumerate(people)])
    ids = {r["email"]: r["id"] for r in rows}
    db.insert("emails", [{"contact_id": r["id"], "step": s, "subject": "hello" if s == 1 else "", "body": f"Hi Inst,\n\nstep {s}",
                          "review_status": "approved"} for r in rows for s in (1, 2, 3)])
    try:
        db.set_setting("instantly_enabled", "false")
        assert "nothing pushed" in instantly.push() and not calls, "must not touch Instantly while disabled"
        print("Nothing is pushed while instantly_enabled is false.")

        for k, v in {**dict.fromkeys(zones, ""), "instantly_enabled": "true", "instantly_campaign_main": "camp-main",
                     "instantly_stats_since": "", "kill_switch": "off", "send_washington": "false"}.items():
            db.set_setting(k, v)
        try:
            instantly.push()
            raise AssertionError("must refuse to push when a step has no footer")
        except RuntimeError as e:
            assert "no footer" in str(e) and not any(p == "/leads" for m, p, b in calls), e
        print("Push refuses to run while a campaign step has no footer ({{accountSignature}}).")

        FOOTER["on"] = True
        ROOM["n"] = 0
        assert "1 NOT pushed: the Instantly plan's upload limit" in instantly.push()
        assert db.select("contacts", id=ids["inst-a@gmail.com"])[0]["status"] == "approved"
        print("Push stops at the Instantly plan's upload limit and leaves the person approved.")
        ROOM["n"] = 5
        out = instantly.push()
        assert "4 uploads left" in out, out
        print(out)
        status = {r["email"]: r["status"] for r in db.client().table("contacts").select("email, status").in_("id", list(ids.values())).execute().data}
        assert status == {"inst-a@gmail.com": "in_instantly", "inst-b@blocked-domain.com": "do_not_contact",
                          "inst-c@gmail.com": "approved", "inst-wa@gmail.com": "approved", "inst-nc@gmail.com": "approved"}, status
        # WA held; NC (Eastern time) waits because no Eastern campaign is set
        lead = next(b for m, p, b in calls if p == "/leads")
        assert lead["campaign"] == "camp-main" and lead["custom_variables"]["body1"] == "Hi Inst,<br/><br/>step 1", lead
        patch = next(b for m, p, b in calls if m == "PATCH")
        sched = patch["campaign_schedule"]["schedules"][0]
        assert patch["open_tracking"] is False and patch["link_tracking"] is False and "stop_on_reply" not in patch, patch
        assert patch["email_list"] == ["a@send.com"], patch  # the airmail inbox never sends
        assert sched["timezone"] == "America/Chicago" and sched["days"] == instantly.WEEKDAYS and sched["timing"]["from"] == "09:00"
        print("Push: uploads with subject1/body1-3 to the contact's time-zone campaign, skips the block list, stale checks and")
        print("zones with no campaign, and sets tracking off and a weekday 9-4 schedule in the campaign's own time zone.")

        print(instantly.stats())
        ev = sorted(r["type"] for r in db.select("events", contact_id=ids["inst-a@gmail.com"]))
        assert ev == ["reply", "sent", "sent", "unsubscribe"], ev
        assert db.select("do_not_contact", email="inst-a@gmail.com"), "a 'stop' reply must land in do_not_contact"
        assert db.select("contacts", id=ids["inst-a@gmail.com"])[0]["status"] == "do_not_contact"
        assert "0 sent, 0 reply" in instantly.stats(), "second pull must not double-count"
        print("Stats: sends, replies and a 'stop' reply become events + do_not_contact, with no double counting.")

        names = ["good", "bad", "catch", "unk", "none", "broke", "sent", "fresh"]
        old_check = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
        more = db.insert("contacts", [{"full_name": f"Inst {x}", "first_name": "Inst", "contact_type": "candidate", "state": "IL",
                                       "jurisdiction": "Testville", "email": f"inst-{x}@gmail.com", "verify_status": "valid",
                                       "verified_at": fresh if x == "fresh" else old_check, "status": "in_instantly"} for x in names])
        ids.update({r["email"]: r["id"] for r in more})
        db.insert("emails", [{"contact_id": r["id"], "step": 1, "subject": "hello", "body": "Hi", "review_status": "approved",
                              "instantly_lead_id": "lead-x"} for r in more])
        LOADED.extend({"id": f"lead-{x}", "email": f"inst-{x}@gmail.com", "status": 1,
                       **({"timestamp_last_contact": fresh} if x == "sent" else {})} for x in names)
        calls.clear()
        assert "7 in Instantly not emailed yet, 6 with" in instantly.recheck(dry_run=True, verifier=FakeVerifier())
        assert not any(m == "DELETE" for m, p, b in calls), "a dry run must change nothing"
        print(instantly.recheck(verifier=FakeVerifier()))
        got = {x: db.select("contacts", id=ids[f"inst-{x}@gmail.com"])[0] for x in names}
        assert {x: (c["status"], c["verify_status"]) for x, c in got.items()} == {
            "good": ("in_instantly", "valid"), "bad": ("new", "invalid"), "catch": ("approved", "catch_all"), "unk": ("approved", "valid"),
            "none": ("approved", "valid"), "broke": ("approved", "valid"), "sent": ("in_instantly", "valid"), "fresh": ("in_instantly", "valid")}, got
        is_old = lambda x: datetime.fromisoformat(got[x]["verified_at"]) < datetime.now(timezone.utc) - timedelta(days=30)
        assert [x for x in names if is_old(x)] == ["unk", "none", "broke", "sent"], "held people must stay stale, so push holds them"
        assert sorted(p for m, p, b in calls if m == "DELETE") == [f"/leads/lead-{x}" for x in ("bad", "broke", "catch", "none", "unk")]
        kept = {x for x in names if db.select("emails", contact_id=ids[f"inst-{x}@gmail.com"])[0]["instantly_lead_id"]}
        assert kept == {"good", "sent", "fresh"}, kept
        print("Recheck: good stays, invalid is removed, and anyone not confirmed leaves Instantly and is held.")

        db.set_setting("ramp_start", "2027-01-05"); db.set_setting("ramp_last", "")
        calls.clear()
        assert instantly.ramp(date(2027, 1, 4)) == "" and instantly.ramp(date(2027, 1, 9)) == "", "not before the start or on weekends"
        out = instantly.ramp(date(2027, 1, 7))  # Thursday = sending day 3: plan 15
        patches = {p: b["daily_limit"] for m, p, b in calls if m == "PATCH"}
        assert patches == {"/accounts/good@send.com": 15, "/accounts/spammy@send.com": 10}, (patches, out)
        assert instantly.ramp(date(2027, 1, 7)) == "", "once a day"
        db.set_setting("kill_switch", "on")
        calls.clear()
        out = instantly.ramp(date(2027, 1, 8))
        assert "Held: kill switch is on" in out and [b for m, p, b in calls if m == "PATCH"] == [{"daily_limit": 10}], out
        db.set_setting("kill_switch", "off")
        ACCOUNTS[0]["daily_limit"] = 25
        calls.clear()
        instantly.ramp(date(2027, 1, 12))
        assert ("PATCH", "/accounts/good@send.com", {"daily_limit": 30}) in calls, calls
        print("Ramp: healthy inboxes step up 5 a weekday to 30 by Jan 12; holds on the kill switch; an inbox landing in spam drops to 10.")
    finally:
        for i in ids.values():
            db.delete("contacts", id=i)
        for e in ids:
            db.delete("do_not_contact", email=e)
        for k, v in old.items():
            db.set_setting(k, v or "")
    print("PASS")


if __name__ == "__main__":
    main()
