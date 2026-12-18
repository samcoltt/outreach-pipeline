"""Instantly API v2: push approved sequences as leads, and pull stats back (Growth plan has no webhooks).

    python -m pipeline push    # only while settings.instantly_enabled is true and the kill switch is off
    python -m pipeline stats   # pulls stats, then the kill-switch check and the daily inbox ramp (ramp)

Each lead carries custom variables subject1, body1, body2, body3; the campaign's 3 steps are just
{{subject1}} / {{body1}}, then {{body2}}, then {{body3}}, each followed by {{accountSignature}} (the footer).
valid addresses go to a main campaign, catch_all to a low-volume one, one of each per US time zone (the contact's
state picks it; see ZONES). Every push first checks each campaign (guard): tracking off, plain text, stop on reply,
weekdays only in business hours in that zone, and a footer in every step.
Docs: developer.instantly.ai (llms.txt lists every endpoint).
"""
import html
import os
import re
import time
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import httpx

from pipeline import db
from pipeline.sources import now

API = "https://api.instantly.ai/api/v2"
STALE_DAYS = 30
STOP = re.compile(r"^\W*(stop|unsubscribe|remove me|take me off)\b", re.I | re.M)
DECLINE = re.compile(r"^\W*(no,?\s+thanks?|no,?\s+thank\s+you|not\s+interested)\b", re.I | re.M)  # footer: reply "no thanks"
RANK = {"in_instantly": 0, "replied": 1, "lost": 1.5, "interested": 2, "won": 3}  # status only moves up, except to lost
_http: httpx.Client | None = None


def http() -> httpx.Client:
    global _http
    if _http is None:
        key = os.environ.get("INSTANTLY_API_KEY")
        if not key:
            raise RuntimeError("Set INSTANTLY_API_KEY in .env (Instantly > Settings > Integrations > API keys, scope: all)")
        _http = httpx.Client(base_url=API, headers={"Authorization": f"Bearer {key}"}, timeout=60)
    return _http


def call(method: str, path: str, **kw):
    for attempt in range(5):
        r = http().request(method, path, **kw)
        if r.status_code == 429 or r.status_code >= 500:  # rate limited or a hiccup: back off and retry
            time.sleep(float(r.headers.get("Retry-After") or 0) or 10 * (attempt + 1))
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"Instantly {method} {path}: {r.status_code} {r.text[:300]}")
        return r.json() if r.content else {}
    raise RuntimeError(f"Instantly {method} {path}: still rate limited after 5 tries")


def pages(method: str, path: str, body: dict):
    """Every item of a paginated list. GET sends body as query params, POST as JSON."""
    cursor = None
    while True:
        args = {**body, "limit": 100, **({"starting_after": cursor} if cursor else {})}
        data = call(method, path, **({"params": args} if method == "GET" else {"json": args}))
        yield from data.get("items", [])
        cursor = data.get("next_starting_after")
        if not cursor or not data.get("items"):
            return
        if path == "/emails":
            time.sleep(3.1)  # this endpoint allows 20 requests a minute


def settings() -> dict:
    return {r["key"]: r["value"] for r in db.select("settings")}


# One campaign per US time zone, so "9 to 4 on weekdays" is the recipient's own 9 to 4.
# Instantly's time zone list has no America/New_York or America/Los_Angeles: these are its entries for each zone.
ZONES = {"eastern": ("America/Detroit", "09:00"), "central": ("America/Chicago", "09:00"),
         "mountain": ("America/Boise", "10:00"),    # 10: Arizona skips daylight time, so its summer 9 is Boise's 10
         "pacific": ("America/Dawson", "10:00")}    # Instantly's "Pacific Time" entry; IANA Dawson is fixed UTC-7, so 10 is >= 9 am PT
LATEST = "17:00"
# ponytail: one zone per state (where most people live); split states (TX panhandle, west KY, FL panhandle) send an hour off.
STATE_ZONE = {**dict.fromkeys("CT DE DC FL GA IN KY ME MD MA MI NH NJ NY NC OH PA RI SC VT VA WV".split(), "eastern"),
              **dict.fromkeys("AL AR IL IA KS LA MN MS MO NE ND OK SD TN TX WI".split(), "central"),
              **dict.fromkeys("AZ CO ID MT NM UT WY".split(), "mountain"),
              **dict.fromkeys("CA NV OR WA".split(), "pacific")}  # AK, HI: no campaign; held
WEEKDAYS = {"0": False, "1": True, "2": True, "3": True, "4": True, "5": True, "6": False}  # "0" is Sunday
FOOTER_MARK = "{{accountSignature}}"  # the inbox signature holds the address and the "no thanks" line
# Writing step bodies over the API: wrap each line in its own <div> ("<div>{{body1}}</div><div><br></div><div>{{accountSignature}}</div>").
# Instantly drops bare text that sits next to tags, so "{{body1}}<br><br>{{accountSignature}}" saves as just "<br /><br />".
NO_SEND = {"sam@capitalwebdesigners.airmailprimary.com"}  # Sam, 2026-12-02: never send campaigns from these inboxes


def setting_key(kind: str, zone: str) -> str:
    """valid -> instantly_campaign_main, catch_all -> instantly_campaign_catchall; zones other than central get a suffix."""
    return f"instantly_campaign_{'main' if kind == 'valid' else 'catchall'}" + ("" if zone == "central" else f"_{zone}")


def campaigns(s: dict) -> dict:
    """{(kind, zone): campaign id} for every campaign set on the Settings page."""
    out = {(k, z): (s.get(setting_key(k, z)) or "").strip() for k in ("valid", "catch_all") for z in ZONES}
    return {k: v for k, v in out.items() if v}


def guard(campaign_id: str, zone: str) -> str:
    """Before every push: tracking off, plain text, stop on reply, weekdays in business hours in the zone's time,
    no NO_SEND inboxes, and a footer in every step. Fixes the settings; refuses to push when a step has no footer."""
    c = call("GET", f"/campaigns/{campaign_id}")
    tz, start = ZONES[zone]
    for i, step in enumerate((c.get("sequences") or [{}])[0].get("steps") or [], 1):
        for v in step.get("variants") or []:
            if FOOTER_MARK not in (v.get("body") or "") and "email you again" not in (v.get("body") or ""):
                raise RuntimeError(f"Instantly campaign '{c.get('name')}' step {i} has no footer: add {FOOTER_MARK} under "
                                   f"its {{{{body{i}}}}} (the inbox signature holds the address and opt-out line). Nothing pushed.")
    fix = {k: v for k, v in {"open_tracking": False, "link_tracking": False, "stop_on_reply": True, "text_only": True}.items()
           if c.get(k) is not v}
    inboxes = c.get("email_list") or []
    if any(e.lower() in NO_SEND for e in inboxes):
        fix["email_list"] = [e for e in inboxes if e.lower() not in NO_SEND]
    sched = c.get("campaign_schedule") or {}
    ok = sched.get("schedules") and all(
        s.get("timezone") == tz and not any(s.get("days", {}).get(d) for d in ("0", "6"))
        and start <= s.get("timing", {}).get("from", "") < s.get("timing", {}).get("to", "") <= LATEST
        for s in sched["schedules"])
    if not ok:
        fix["campaign_schedule"] = {**{k: v for k, v in sched.items() if k in ("start_date", "end_date") and v},
                                    "schedules": [{"name": "Weekdays", "timing": {"from": start, "to": "16:00"},
                                                   "days": WEEKDAYS, "timezone": tz}]}
    if fix:
        call("PATCH", f"/campaigns/{campaign_id}", json=fix)
    return c.get("name", campaign_id)


def copy_campaign(src_id: str, kind: str, zone: str) -> str:
    """Make a zone's campaign from the central one (same steps and limits), save its id in Settings. Run once per zone.
    It starts with no inboxes and paused: attach the sending inboxes and start it in Instantly."""
    c = call("GET", f"/campaigns/{src_id}")
    tz, start = ZONES[zone]
    body = {k: c[k] for k in ("sequences", "daily_limit", "stop_on_auto_reply", "text_only") if c.get(k) is not None}
    new = call("POST", "/campaigns", json={**body, "name": f"{c['name']} - {zone.title()}", "open_tracking": False,
                                           "link_tracking": False, "stop_on_reply": True,
                                           "campaign_schedule": {"schedules": [{"name": "Weekdays", "timing": {"from": start, "to": "16:00"},
                                                                                "days": WEEKDAYS, "timezone": tz}]}})
    db.set_setting(setting_key(kind, zone), new["id"])
    return new["id"]


def blocked() -> tuple[set, set]:
    """(emails, domains) we must never upload: do_not_contact plus Instantly's workspace block list."""
    emails = {r["email"] for r in db.all_rows(db.client().table("do_not_contact").select("email").order("email"))}
    domains = set()
    for e in pages("GET", "/block-lists-entries", {}):
        (domains if e.get("is_domain") else emails).add(e["bl_value"].lower())
    return emails, domains


def to_html(text: str) -> str:
    return html.escape(text).replace("\n", "<br/>")


def log_run(job: str):
    return db.insert("runs", {"job": job, "summary": "running"})[0]["id"]


def finish(run_id, ok: bool, summary: str):
    db.update("runs", {"finished_at": now(), "ok": ok, "summary": summary[:1000]}, id=run_id)


# ---------- push ----------

def push() -> str:
    s = settings()
    skip = ("Instantly is off (Settings > instantly_enabled is false): nothing pushed" if s.get("instantly_enabled") != "true"
            else "Kill switch is on: nothing pushed" if s.get("kill_switch") == "on" else None)
    if skip:
        finish(log_run("push"), True, skip)  # still logged, so the health panel shows the schedule is alive
        return skip
    camp = campaigns(s)
    if not camp:
        raise RuntimeError("Set instantly_campaign_main (and instantly_campaign_catchall) on the Settings page")
    run_id = log_run("push")
    n = {"pushed": 0, "blocked": 0, "stale": 0, "no_campaign": 0, "incomplete": 0, "duplicate": 0, "held_wa": 0, "no_room": 0}
    try:
        room = lead_room()
        names = {k: guard(v, k[1]) for k, v in camp.items()}
        bl_emails, bl_domains = blocked()
        stale = datetime.now(timezone.utc) - timedelta(days=STALE_DAYS)
        todo = db.all_rows(db.client().table("contacts").select("*").eq("status", "approved")
                           .in_("verify_status", ["valid", "catch_all"]).order("id"))
        send_wa = s.get("send_washington") == "true"
        for c in todo:
            if c["state"] == "WA" and not send_wa:
                n["held_wa"] += 1  # Washington waits until Sam turns on send_washington (RCW 42.56.070)
                continue
            email = c["email"].lower()
            if email in bl_emails or email.rsplit("@", 1)[1] in bl_domains:
                db.upsert("do_not_contact", {"email": email, "reason": "on block list at push"}, on_conflict="email")
                db.update("contacts", {"status": "do_not_contact"}, id=c["id"])
                n["blocked"] += 1
                continue
            if not c["verified_at"] or datetime.fromisoformat(c["verified_at"]) < stale:
                n["stale"] += 1  # the verify job re-checks it; it goes out on a later push
                continue
            where = (c["verify_status"], STATE_ZONE.get(c["state"] or ""))
            if where not in camp:
                n["no_campaign"] += 1  # no campaign for this address type in this time zone: waits until one is set
                continue
            seq = {e["step"]: e for e in db.client().table("emails").select("*").eq("contact_id", c["id"])
                   .eq("review_status", "approved").is_("instantly_lead_id", "null").execute().data}
            if sorted(seq) != [1, 2, 3]:
                n["incomplete"] += 1
                continue
            if room is not None and room <= 0:
                n["no_room"] += 1  # the Instantly plan's upload limit is used up: waits for an upgrade
                continue
            lead = call("POST", "/leads", json={
                "campaign": camp[where], "email": email, "first_name": c["first_name"],
                "last_name": c["full_name"].split()[-1], "company_name": c["jurisdiction"], "skip_if_in_workspace": True,
                "custom_variables": {"subject1": seq[1]["subject"], "body1": to_html(seq[1]["body"]),
                                     "body2": to_html(seq[2]["body"]), "body3": to_html(seq[3]["body"])}})
            if not lead.get("id"):
                n["duplicate"] += 1  # already somewhere in the workspace; Instantly skipped it
                continue
            for e in seq.values():
                db.update("emails", {"instantly_lead_id": lead["id"]}, id=e["id"])
            db.update("contacts", {"status": "in_instantly"}, id=c["id"])
            n["pushed"] += 1
            room = None if room is None else room - 1
        summary = (f"{n['pushed']} pushed to {', '.join(names.values())}; {n['blocked']} blocked, {n['stale']} need "
                   f"re-verifying, {n['no_campaign']} with no campaign for their time zone, {n['incomplete']} incomplete, "
                   f"{n['duplicate']} already in Instantly, {n['held_wa']} Washington held (send_washington is off)"
                   + (f"; {n['no_room']} NOT pushed: the Instantly plan's upload limit is used up (upgrade the plan)"
                      if n["no_room"] else f"; {room} uploads left on the Instantly plan" if room is not None else ""))
        finish(run_id, not n["no_room"], summary)  # not ok = an Overview alert
        return summary
    except Exception as e:
        finish(run_id, False, repr(e))
        raise


def lead_room() -> int | None:
    """Uploads left on the Instantly plan. It's a lifetime total (Growth: 1,000): deleting leads frees none.
    None if Instantly won't say, and then push doesn't limit itself."""
    try:
        o = call("GET", "/workspace-billing/plan-details")["subscriptions"]["outreach"]
        return o["total_lead_limit"] - o["current_lead_count"]
    except Exception:
        return None


# ---------- recheck ----------

def recheck(dry_run: bool = False, verifier=None) -> str:
    """People already loaded in Instantly but not emailed yet, whose address check is over STALE_DAYS old: check them
    again with MillionVerifier. push() only checks the age before loading, so a long pause needs this.
    Still good: stays. Invalid: removed for good. Anyone else leaves Instantly and goes back to "approved", where
    push() holds them until the verify job re-checks them (or sends a fresh catch_all to the catch-all campaign).
    So nobody stays loaded on an old check, even when credits run out. Ignores verify_enabled: it never uses Reacher."""
    from pipeline import verify
    if verifier is None:
        key = os.environ.get("MILLIONVERIFIER_API_KEY")
        if not key:
            raise RuntimeError("Set MILLIONVERIFIER_API_KEY in .env to re-check the people in Instantly")
        verifier = verify.MillionVerifier(key)
    run_id = None if dry_run else log_run("recheck")
    n = {"good": 0, "invalid": 0, "catch_all": 0, "held": 0}
    try:
        cutoff = datetime.now(timezone.utc) - timedelta(days=STALE_DAYS)
        loaded = {c["email"].lower(): c for c in db.all_rows(
            db.client().table("contacts").select("id, email, verified_at").eq("status", "in_instantly").order("id"))}
        unsent = [(kind, lead, loaded[lead["email"].lower()])
                  for (kind, _), cid in campaigns(settings()).items()
                  for lead in list(pages("POST", "/leads/list", {"campaign": cid}))
                  if lead.get("status") == 1 and not lead.get("timestamp_last_contact") and lead["email"].lower() in loaded]
        due = [u for u in unsent if not u[2]["verified_at"] or datetime.fromisoformat(u[2]["verified_at"]) < cutoff]
        if dry_run:
            return (f"{len(unsent)} in Instantly not emailed yet, {len(due)} with a check over {STALE_DAYS} days old; "
                    f"{verifier.credits_left()} {verifier.NAME} credits (dry run, nothing changed)")
        for kind, lead, c in due:
            result = verifier.check(c["email"]) if verifier.credits_left() > 0 else None
            fresh = {"verify_status": result, "verified_at": now(), "verified_by": verifier.NAME}
            if result == "valid" or (result == "catch_all" and kind == "catch_all"):
                db.update("contacts", fresh, id=c["id"])
                n["good"] += 1
                continue
            call("DELETE", f"/leads/{lead['id']}")  # first: if anything after this fails, they still can't be emailed
            if result == "invalid":
                fields = {**fresh, "status": "new"}
            elif result == "catch_all":
                fields = {**fresh, "status": "approved"}
            else:
                fields = {"status": "approved"}  # unknown, no answer or no credits: keep the old date, so verify re-checks
            db.update("contacts", fields, id=c["id"])
            db.update("emails", {"instantly_lead_id": None}, contact_id=c["id"])
            n[result if result in ("invalid", "catch_all") else "held"] += 1
        summary = (f"{len(due)} of {len(unsent)} unsent people needed a new check: {n['good']} still good, {n['invalid']} invalid "
                   f"and removed, {n['catch_all']} moving to the catch-all campaign, {n['held']} taken out until verify "
                   f"re-checks them")
        finish(run_id, True, summary)
        return summary
    except Exception as e:
        if run_id:
            finish(run_id, False, repr(e))
        raise


# ---------- stats ----------

def set_status(c: dict, target: str):
    cur = c["status"]
    if cur in ("do_not_contact", target):
        return
    if target == "do_not_contact" or (target == "lost" and cur != "won") or RANK.get(target, -1) > RANK.get(cur, -1):
        fields = {"status": target, **({"verify_status": "invalid"} if c.get("_bounced") else {})}
        db.update("contacts", fields, id=c["id"])
        c["status"] = target


def opt_out(text: str) -> str | None:
    """"unsubscribe" (stop / unsubscribe / remove me), "declined" (no thanks / not interested), or None.
    Both mean never email again (the footer promises it); only "unsubscribe" counts toward the kill switch.
    Only their new words count: the quoted email below a reply carries our own footer."""
    from pipeline.inbound import strip_quoted
    fresh = "\n".join(ln for ln in strip_quoted(text).splitlines() if "email you again" not in ln)
    return "unsubscribe" if STOP.search(fresh) else "declined" if DECLINE.search(fresh) else None


def unsubscribe(c: dict, why: str):
    db.upsert("do_not_contact", {"email": c["email"].lower(), "reason": why}, on_conflict="email")
    try:
        call("POST", "/block-lists-entries", json={"bl_value": c["email"].lower()})
    except RuntimeError:
        pass  # already on the block list
    set_status(c, "do_not_contact")


def stats() -> str:
    s = settings()
    camp = campaigns(s)
    if not camp:
        skip = "Instantly isn't set up yet (no campaign ids in Settings): nothing to pull"
        finish(log_run("stats"), True, skip)
        return skip
    run_id = log_run("stats")
    started = datetime.now(timezone.utc)
    try:
        rows = db.all_rows(db.client().table("emails").select("id, contact_id, variant_id, step")
                           .not_.is_("instantly_lead_id", "null").order("id"))
        steps: dict[int, dict[int, dict]] = {}
        for e in rows:
            steps.setdefault(e["contact_id"], {})[e["step"]] = e
        contacts = {}
        for i in range(0, len(steps), 200):
            for c in db.client().table("contacts").select("*").in_("id", list(steps)[i:i + 200]).execute().data:
                contacts[c["email"].lower()] = c
        # ponytail: loads every Instantly event id; switch to a per-batch lookup past ~50k events
        seen = {r["external_id"] for r in db.all_rows(db.client().table("events").select("external_id")
                                                       .like("external_id", "instantly:%").order("id"))}
        sent_count = {}
        for r in db.all_rows(db.client().table("events").select("contact_id").eq("type", "sent").order("id")):
            sent_count[r["contact_id"]] = sent_count.get(r["contact_id"], 0) + 1
        new = {"sent": 0, "reply": 0, "positive_reply": 0, "unsubscribe": 0, "bounce": 0, "won": 0}

        def event(c, kind, ext, when, step=None, raw=None):
            if ext in seen:
                return False
            e = steps[c["id"]].get(step or 1, {})
            db.insert("events", {"contact_id": c["id"], "email_id": e.get("id") if step else None,
                                 "variant_id": e.get("variant_id"), "type": kind, "occurred_at": when or now(),
                                 "external_id": ext, "raw": raw})
            seen.add(ext)
            new[kind] += 1
            return True

        since = s.get("instantly_stats_since") or None
        for cid in camp.values():
            # Sends and replies, oldest first, so each lead's sends number 1, 2, 3.
            for kind in ("sent", "received"):
                params = {"campaign_id": cid, "email_type": kind, "sort_order": "asc",
                          **({"min_timestamp_created": since} if since else {})}
                for m in pages("GET", "/emails", params):
                    lead = (m.get("lead") or (m.get("to_address_email_list") if kind == "sent" else m.get("from_address_email")) or "").lower()
                    c = contacts.get(lead.split(",")[0].strip())
                    if not c:
                        continue
                    if kind == "sent":
                        step = min(sent_count.get(c["id"], 0) + 1, 3)
                        if event(c, "sent", f"instantly:email:{m['id']}", m.get("timestamp_email"), step,
                                 {"id": m["id"], "step": m.get("step"), "subject": m.get("subject")}):
                            sent_count[c["id"]] = sent_count.get(c["id"], 0) + 1
                            if steps[c["id"]].get(step):
                                db.update("emails", {"sent_at": m.get("timestamp_email") or now()}, id=steps[c["id"]][step]["id"])
                    elif not m.get("is_auto_reply"):
                        if event(c, "reply", f"instantly:{c['id']}:reply", m.get("timestamp_email"),  # one per person
                                 raw={"id": m["id"], "preview": (m.get("content_preview") or "")[:500]}):
                            set_status(c, "replied")
                        out = opt_out((m.get("body") or {}).get("text") or m.get("content_preview") or "")
                        if out == "unsubscribe":
                            if event(c, "unsubscribe", f"instantly:{c['id']}:unsubscribe", m.get("timestamp_email")):
                                unsubscribe(c, "replied stop")
                        elif out == "declined" and c.get("status") != "do_not_contact":
                            unsubscribe(c, "replied no thanks")

            # Lead status: bounces, unsubscribes, interest.
            for lead in pages("POST", "/leads/list", {"campaign": cid}):
                c = contacts.get((lead.get("email") or "").lower())
                if not c:
                    continue
                lid, st, interest = lead["id"], lead.get("status"), lead.get("lt_interest_status")
                if st == -1:
                    c["_bounced"] = True
                    event(c, "bounce", f"instantly:{lid}:bounce", lead.get("timestamp_updated"))
                    set_status(c, "lost")
                if st == -2 and event(c, "unsubscribe", f"instantly:{c['id']}:unsubscribe", lead.get("timestamp_updated")):
                    unsubscribe(c, "unsubscribed in Instantly")
                if interest in (1, 2, 3):
                    event(c, "positive_reply", f"instantly:{lid}:positive", lead.get("timestamp_last_interest_change"))
                    set_status(c, "interested")
                elif interest == 4:
                    event(c, "won", f"instantly:{lid}:won", lead.get("timestamp_last_interest_change"))
                    set_status(c, "won")
                elif interest == -1 and c.get("status") != "do_not_contact":
                    unsubscribe(c, "marked not interested in Instantly")  # the footer promises no more email
                elif interest in (-2, -3):
                    set_status(c, "lost")
        db.set_setting("instantly_stats_since", (started - timedelta(days=1)).isoformat())  # overlap; ids dedupe
        summary = "new events: " + ", ".join(f"{v} {k}" for k, v in new.items())
        finish(run_id, True, summary)
        return summary
    except Exception as e:
        finish(run_id, False, repr(e))
        raise


# ---------- inbox ramp ----------
RAMP = (10, 10, 15, 20, 25, 30)  # each inbox's daily limit on sending day 1, 2, 3... from settings.ramp_start; 30 = full
RAMP_BOUNCE = 0.015  # no step up while 7-day bounces are above this (the kill switch trips at 2%)
RAMP_MIN_SCORE = 90  # an inbox under this warmup score, or under 90% landing in the inbox, drops back to RAMP[0]
CT = ZoneInfo("America/Chicago")


def ramp(today: date | None = None) -> str:
    """Once a weekday (it rides on the stats job): step each healthy inbox's daily limit up by 5, along RAMP.
    Holds while the kill switch is on, Instantly is off or 7-day bounces are high. A sick inbox (not active, warmup off,
    low warmup score, or warmup mail landing in spam) drops back to RAMP[0] and climbs again once it's healthy.
    Never lowers a limit Sam set above the plan on purpose."""
    s = settings()
    today = today or datetime.now(CT).date()
    start = s.get("ramp_start")
    if not start or today.weekday() >= 5 or today.isoformat() < start or s.get("ramp_last") == today.isoformat():
        return ""
    db.set_setting("ramp_last", today.isoformat())  # first, so two stats runs at once can't both step
    run_id = log_run("ramp")
    try:
        first = date.fromisoformat(start)
        day = sum((first + timedelta(i)).weekday() < 5 for i in range((today - first).days))  # sending days before today
        target = RAMP[min(day, len(RAMP) - 1)]
        week = (today - timedelta(days=7)).isoformat()
        count = lambda t: (db.client().table("events").select("id", count="exact").eq("type", t)
                           .gte("occurred_at", week).limit(1).execute().count or 0)
        sends, bounces = count("sent"), count("bounce")
        hold = ("kill switch is on" if s.get("kill_switch") == "on"
                else "Instantly is off" if s.get("instantly_enabled") != "true"
                else f"bounces at {bounces / sends:.1%} over 7 days" if sends and bounces / sends > RAMP_BOUNCE else None)
        accounts = [a for a in call("GET", "/accounts", params={"limit": 100})["items"] if a["email"].lower() not in NO_SEND]
        warm = call("POST", "/accounts/warmup-analytics", json={"emails": [a["email"] for a in accounts]}).get("email_date_data", {})
        cutoff = (today - timedelta(days=6)).isoformat()
        changes, sick = [], []
        for a in accounts:
            days = [d for k, d in warm.get(a["email"], {}).items() if k >= cutoff]
            inbox, spam = sum(d.get("landed_inbox", 0) for d in days), sum(d.get("landed_spam", 0) for d in days)
            bad = (a["status"] != 1 or a["warmup_status"] != 1 or (a.get("stat_warmup_score") or 0) < RAMP_MIN_SCORE
                   or (inbox + spam > 0 and inbox / (inbox + spam) < 0.9))
            cur = a.get("daily_limit") or RAMP[0]
            new = RAMP[0] if bad else cur if hold else max(cur, min(cur + 5, target))
            if bad:
                sick.append(a["email"])
            if new != cur:
                call("PATCH", f"/accounts/{a['email']}", json={"daily_limit": new})
                changes.append(f"{a['email']} {cur}->{new}")
        summary = (f"sending day {day + 1}, plan {target} a day per inbox: "
                   + ("; ".join(changes) or "no change")
                   + (f". Held: {hold}" if hold else "")
                   + (f". Dropped back to {RAMP[0]} until healthy: {', '.join(sick)}" if sick else ""))
        finish(run_id, not sick, summary)
        return "ramp: " + summary
    except Exception as e:
        finish(run_id, False, repr(e))
        raise
