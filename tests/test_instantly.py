"""push + stats against a fake Instantly (no account needed) and your real Supabase. Run: python -m tests.test_instantly"""
import json
from datetime import datetime, timedelta, timezone

import httpx

from pipeline import db, instantly

calls = []


def fake(request: httpx.Request) -> httpx.Response:
    path, body = request.url.path.removeprefix("/api/v2"), json.loads(request.content or b"{}")
    calls.append((request.method, path, body))
    p = dict(request.url.params)
    if path == "/campaigns/camp-main":
        return httpx.Response(200, json={"id": "camp-main", "name": "Test campaign", "open_tracking": True}) \
            if request.method == "GET" else httpx.Response(200, json={"id": "camp-main"})
    if path == "/block-lists-entries":
        return httpx.Response(200, json={"items": [{"bl_value": "blocked-domain.com", "is_domain": True}]}
                              if request.method == "GET" else {"id": "x"})
    if path == "/leads":
        return httpx.Response(200, json={"id": "lead-a", "email": body["email"]})
    if path == "/emails" and p["email_type"] == "sent":
        return httpx.Response(200, json={"items": [
            {"id": "m1", "lead": "inst-a@gmail.com", "timestamp_email": "2026-11-20T15:00:00Z", "step": 0},
            {"id": "m2", "lead": "inst-a@gmail.com", "timestamp_email": "2026-11-23T15:00:00Z", "step": 1}]})
    if path == "/emails":
        return httpx.Response(200, json={"items": [{"id": "m3", "lead": "inst-a@gmail.com", "is_auto_reply": 0,
                                                    "timestamp_email": "2026-11-24T09:00:00Z", "content_preview": "Stop emailing me please"}]})
    if path == "/leads/list":
        return httpx.Response(200, json={"items": [{"id": "lead-a", "email": "inst-a@gmail.com", "status": 1}]})
    return httpx.Response(404, json={"error": path})


def main():
    instantly._http = httpx.Client(base_url=instantly.API, transport=httpx.MockTransport(fake))
    keys = ["instantly_enabled", "instantly_campaign_main", "instantly_campaign_catchall", "instantly_stats_since", "kill_switch", "send_washington"]
    old = {k: db.get_setting(k) for k in keys}
    fresh, stale = datetime.now(timezone.utc).isoformat(), (datetime.now(timezone.utc) - timedelta(days=40)).isoformat()
    people = [("inst-a@gmail.com", fresh), ("inst-b@blocked-domain.com", fresh), ("inst-c@gmail.com", stale), ("inst-wa@gmail.com", fresh)]
    rows = db.insert("contacts", [{"full_name": f"Inst Test {i}", "first_name": "Inst", "contact_type": "candidate", "email": e,
                                   "verify_status": "valid", "verified_at": v, "status": "approved", "jurisdiction": "Testville",
                                   "state": "WA" if "-wa@" in e else "NC"}
                                  for i, (e, v) in enumerate(people)])
    ids = {r["email"]: r["id"] for r in rows}
    db.insert("emails", [{"contact_id": r["id"], "step": s, "subject": "hello" if s == 1 else "", "body": f"Hi Inst,\n\nstep {s}",
                          "review_status": "approved"} for r in rows for s in (1, 2, 3)])
    try:
        db.set_setting("instantly_enabled", "false")
        assert "nothing pushed" in instantly.push() and not calls, "must not touch Instantly while disabled"
        print("Nothing is pushed while instantly_enabled is false.")

        for k, v in {"instantly_enabled": "true", "instantly_campaign_main": "camp-main", "instantly_campaign_catchall": "",
                     "instantly_stats_since": "", "kill_switch": "off", "send_washington": "false"}.items():
            db.set_setting(k, v)
        print(instantly.push())
        status = {r["email"]: r["status"] for r in db.client().table("contacts").select("email, status").in_("id", list(ids.values())).execute().data}
        assert status == {"inst-a@gmail.com": "in_instantly", "inst-b@blocked-domain.com": "do_not_contact",
                          "inst-c@gmail.com": "approved", "inst-wa@gmail.com": "approved"}, status  # WA held
        lead = next(b for m, p, b in calls if p == "/leads")
        assert lead["campaign"] == "camp-main" and lead["custom_variables"]["body1"] == "Hi Inst,<br/><br/>step 1", lead
        assert ("PATCH", "/campaigns/camp-main", {"open_tracking": False, "link_tracking": False}) in calls
        print("Push: uploads with subject1/body1-3, skips the block list and stale verifications, turns tracking off.")

        print(instantly.stats())
        ev = sorted(r["type"] for r in db.select("events", contact_id=ids["inst-a@gmail.com"]))
        assert ev == ["reply", "sent", "sent", "unsubscribe"], ev
        assert db.select("do_not_contact", email="inst-a@gmail.com"), "a 'stop' reply must land in do_not_contact"
        assert db.select("contacts", id=ids["inst-a@gmail.com"])[0]["status"] == "do_not_contact"
        assert "0 sent, 0 reply" in instantly.stats(), "second pull must not double-count"
        print("Stats: sends, replies and a 'stop' reply become events + do_not_contact, with no double counting.")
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
