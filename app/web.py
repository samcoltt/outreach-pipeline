"""Dashboard routes. Every page reads Supabase live."""
import html
import os
import subprocess
import time
import sys
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from pipeline import db, optimizer, sources as pipeline_sources, writer, records, verify as pipeline_verify
from pipeline import experiment, learn, mockup
from pipeline.__main__ import JOBS

HERE = Path(__file__).parent
app = FastAPI()
app.mount("/static", StaticFiles(directory=HERE / "static"), name="static")
mockup.PREVIEWS.mkdir(exist_ok=True)
app.mount("/previews", StaticFiles(directory=mockup.PREVIEWS, html=True), name="previews")  # mockups, viewable before they're published
templates = Jinja2Templates(directory=HERE / "templates")

STATUSES = ["new", "skipped_has_site", "no_public_email", "queued", "drafted", "approved", "in_instantly", "replied", "interested", "won", "lost", "do_not_contact"]
VERIFY = ["unverified", "valid", "invalid", "catch_all", "unknown"]
TYPES = ["candidate", "officeholder"]
WEBSITE = {"has site": ("eq", True), "no site": ("eq", False), "not checked": ("is_", "null")}
HAS_EMAIL = {"has email": ("not_is", "null"), "no email": ("is_", "null")}
CHOICES = {"writer": ["claude", "ollama"], "auto_approve": ["false", "true"], "instantly_enabled": ["false", "true"], "kill_switch": ["off", "on"],
           "website_check_enabled": ["false", "true"], "send_washington": ["false", "true"],
           "reacher_fallback_millionverifier": ["false", "true"], "verify_enabled": ["false", "true"],
           "style_experiment": ["on", "off"], "auto_learn": ["true", "false"], "auto_approve_angles": ["true", "false"],
           "inbound_enabled": ["true", "false"]}
LOW_CREDITS = 200  # warn on Overview below this MillionVerifier balance (only when MillionVerifier is the verifier)
LONG_TEXT = {"footer_address", "offer_text"}


def ts(value):
    if not value:
        return ""
    return datetime.fromisoformat(value).astimezone().strftime("%b %d %H:%M")


templates.env.filters["ts"] = ts


def q(table):
    return db.client().table(table)


def ago(**kw):
    return (datetime.now(timezone.utc) - timedelta(**kw)).isoformat()


def render(request: Request, name: str, **ctx):
    settings = {r["key"]: r["value"] for r in db.select("settings")}
    last_runs = {}
    for r in q("runs").select("*").order("started_at", desc=True).limit(200).execute().data:
        last_runs.setdefault(r["job"], r)
    return templates.TemplateResponse(request, name, {
        "page": name.removesuffix(".html"), "settings": settings, "last_runs": last_runs, "jobs": JOBS, **ctx})


async def form(request: Request) -> dict:
    # stdlib parsing, so FastAPI doesn't need the python-multipart package
    return {k: v[0] for k, v in parse_qs((await request.body()).decode(), keep_blank_values=True).items()}


def back(url: str):
    return RedirectResponse(url, status_code=303)


@app.middleware("http")
async def same_origin_posts(request: Request, call_next):
    # A web page open in your normal browser could otherwise POST to localhost and flip settings.
    origin = request.headers.get("origin")
    if request.method == "POST" and origin and origin != f"{request.url.scheme}://{request.url.netloc}":
        return HTMLResponse("Blocked cross-site request", 403)
    response = await call_next(request)
    if request.url.path.startswith("/previews"):
        # Mockups are written by Claude from strangers' emails: run them sandboxed, as their own origin, unable to
        # reach this dashboard or the network. (POSTs from them carry Origin: null, which the check above blocks.)
        response.headers["Content-Security-Policy"] = mockup.CSP
    return response


@app.exception_handler(Exception)
async def show_error(request: Request, exc: Exception):
    return HTMLResponse(f"<body style='background:#131722;color:#F23645;font:13px Segoe UI,sans-serif;padding:24px'>"
                        f"<b>Something broke:</b><pre>{html.escape(repr(exc))}</pre></body>", 500)


@app.get("/")
def overview(request: Request):
    # ponytail: pages through every row; swap for a SQL count view if this gets slow (50k+ rows)
    rows = db.all_rows(q("contacts").select("state, status, verify_status, email, email_check, contact_type, "
                                            "has_good_website, election_date, test_run, term_end, next_election").order("id"))
    statuses = Counter(r["status"] for r in rows)
    funnel = funnel_by_state(rows)
    oh_funnel = officeholder_funnel(rows)
    queue = db.all_rows(q("send_order").select("state, office_tier, office_tier_id, verify_status, verified_at, status").order("queue_rank"))
    tiers = tier_counts(queue)
    credits = credit_outlook(queue)
    verify = Counter(r["verify_status"] if r["email"] else "no email" for r in rows)
    week = Counter(r["type"] for r in db.all_rows(q("events").select("type").gte("occurred_at", ago(days=7)).order("id")))
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    sent_today = q("events").select("id", count="exact").eq("type", "sent").gte("occurred_at", midnight).limit(1).execute().count
    pending = q("emails").select("id", count="exact").eq("review_status", "pending").limit(1).execute().count
    sent = week["sent"]
    rates = {k: (f"{week[k] / sent:.1%}" if sent else "-") for k in ("reply", "positive_reply", "bounce", "unsubscribe")}
    return render(request, "overview.html", funnel=funnel, funnel_steps=FUNNEL, oh_funnel=oh_funnel, oh_steps=OH_FUNNEL, tiers=tiers, credits=credits,
                  low_credits=LOW_CREDITS, statuses=statuses, all_statuses=STATUSES, verify=verify, all_verify=VERIFY, week=week, rates=rates,
                  bounce_high=sent >= 50 and week["bounce"] / sent > 0.02, sent_today=sent_today or 0, pending=pending or 0)


FUNNEL = ["scraped", "has email", "passes free checks", "verified"]


def funnel_by_state(rows: list[dict]) -> list[tuple]:
    """[(state, [count per FUNNEL step])] for candidates in upcoming elections, then a total row."""
    today, by = date.today().isoformat(), {}
    for r in rows:
        if r["contact_type"] != "candidate" or r["test_run"] or (r["election_date"] or today) < today:
            continue
        steps = [True, bool(r["email"]), r["email_check"] == "pass", r["verify_status"] in ("valid", "catch_all")]
        counts = by.setdefault(r["state"] or "?", [0] * len(FUNNEL))
        for i in range(len(FUNNEL)):
            counts[i] += all(steps[:i + 1])
    out = sorted(by.items(), key=lambda kv: -kv[1][0])
    return out + [("All", [sum(c[i] for _, c in out) for i in range(len(FUNNEL))])]


OH_FUNNEL = ["officeholders found", "passes free checks", "verified", "queued"]
SENDABLE = {"new", "queued", "drafted", "approved", "in_instantly"}


def officeholder_funnel(rows: list[dict]) -> list[tuple]:
    """[(state, [count per OH_FUNNEL step])] for officeholders still serving, then a total row."""
    today, by = date.today().isoformat(), {}
    for r in rows:
        if r["contact_type"] != "officeholder" or (r["term_end"] or "") <= today or (r["next_election"] or "9") <= today:
            continue
        steps = [True, r["email_check"] == "pass", r["verify_status"] in ("valid", "catch_all"), r["status"] in SENDABLE]
        counts = by.setdefault(r["state"] or "?", [0] * len(OH_FUNNEL))
        for i in range(len(OH_FUNNEL)):
            counts[i] += all(steps[:i + 1])
    out = sorted(by.items(), key=lambda kv: -kv[1][0])
    return out + [("All", [sum(c[i] for _, c in out) for i in range(len(OH_FUNNEL))])]


def tier_counts(queue: list[dict]) -> list[tuple]:
    """[(state, [tier 1, tier 2, tier 3, needs a tier, total])] over the send queue, Washington last, then 'All'."""
    by = {}
    for r in queue:
        c = by.setdefault(r["state"] or "?", [0, 0, 0, 0, 0])
        c[r["office_tier"] - 1] += 1
        c[3] += r["office_tier_id"] is None
        c[4] += 1
    out = sorted(by.items(), key=lambda kv: (kv[0] == "WA", -kv[1][4]))
    return out + [("All", [sum(c[i] for _, c in out) for i in range(5)])]


_balance = {"at": -1e9, "value": None}


def mv_balance() -> int | None:
    """MillionVerifier credits, asked at most every 10 minutes. None = no key or the API didn't answer."""
    key = os.environ.get("MILLIONVERIFIER_API_KEY")
    if key and time.monotonic() - _balance["at"] > 600:
        try:
            _balance["value"] = pipeline_verify.MillionVerifier(key).credits_left()
        except Exception:
            _balance["value"] = None
        _balance["at"] = time.monotonic()
    return _balance["value"]


def credit_outlook(queue: list[dict]) -> dict:
    """Balance, and credits the next 30 days of sending need: one per contact sent (daily_draft_limit a day)
    that doesn't already have a check under 30 days old."""
    fresh = (datetime.now(timezone.utc) - timedelta(days=pipeline_verify.STALE_DAYS)).isoformat()
    ready = sum(1 for r in queue if r["verify_status"] in ("valid", "catch_all") and (r["verified_at"] or "") > fresh)
    need = max(int(db.get_setting("daily_draft_limit") or 0) * 30 - ready, 0)
    paid = pipeline_verify.provider() == "millionverifier"
    return {"balance": mv_balance(), "need": need, "ready": ready, "paid": paid,
            "provider": "MillionVerifier" if paid else "Reacher (free)"}


@app.get("/contacts")
def contacts(request: Request):
    f = {k: request.query_params[k].strip() for k in ("state", "contact_type", "status", "verify_status")
         if request.query_params.get(k, "").strip()}
    query = q("contacts").select("id, full_name, office, jurisdiction, state, contact_type, email, verify_status, verified_by, status, "
                                 "election_date, has_good_website, website_url")
    for k, v in f.items():
        query = query.eq(k, v.upper() if k == "state" else v)
    for name, col, choices in (("website", "has_good_website", WEBSITE), ("has_email", "email", HAS_EMAIL)):
        op, val = choices.get(request.query_params.get(name, ""), (None, None))
        if op:
            f[name] = request.query_params[name]
            query = query.not_.is_(col, val) if op == "not_is" else getattr(query, op)(col, val)
    rows = query.order("id", desc=True).limit(1000).execute().data
    return render(request, "contacts.html", rows=rows, f=f, types=TYPES, statuses=STATUSES, verify=VERIFY,
                  website=list(WEBSITE), has_email=list(HAS_EMAIL))


@app.get("/contacts/{cid}")
def contact_detail(request: Request, cid: int):
    found = db.select("contacts", id=cid)
    if not found:
        raise HTTPException(404)
    emails = q("emails").select("*").eq("contact_id", cid).order("step").execute().data
    events = q("events").select("*").eq("contact_id", cid).order("occurred_at", desc=True).execute().data
    return templates.TemplateResponse(request, "contact_drawer.html", {"c": found[0], "emails": emails, "events": events})


@app.get("/sources")
def sources(request: Request):
    return render(request, "sources.html", rows=q("sources").select("*").order("state").order("name").execute().data)


@app.post("/sources/{sid}/run")
def run_source(sid: int):
    found = db.select("sources", id=sid)
    if not found:
        raise HTTPException(404)
    try:
        pipeline_sources.run(found[0]["parser"])
    except Exception:
        pass  # run() already saved the error to sources.last_error, which the page shows
    return back("/sources")


def writing() -> bool:
    r = q("runs").select("started_at, finished_at").eq("job", "write").order("started_at", desc=True).limit(1).execute().data
    return bool(r) and not r[0]["finished_at"] and r[0]["started_at"] > ago(hours=3)


@app.get("/drafts")
def drafts(request: Request):
    rows = (q("emails").select("*, contacts(full_name, office, jurisdiction, state, email, verify_status, email_source, notes)")
            .in_("review_status", ["pending", "flagged"]).order("contact_id").order("step").execute().data)
    groups = {}
    for e in rows:
        e["checks"] = e["checks"] or {"words": len(e["body"].split()), "limit": writer.WORD_LIMITS[e["step"]], "problems": []}
        g = groups.setdefault(e["contact_id"], {"contact": e["contacts"], "emails": [], "flagged": False})
        g["emails"].append(e)
        g["flagged"] |= e["review_status"] == "flagged"
    return render(request, "drafts.html", groups=groups, unsure_tag=records.UNSURE, writing=writing(),
                  room=max(int(db.get_setting("daily_draft_limit") or 0) - writer.drafted_today(), 0))


@app.post("/drafts/write")
def write_drafts():
    # Runs on this computer in the background (it needs your Claude login); progress shows in Job health.
    if not writing():
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        subprocess.Popen([sys.executable, "-m", "pipeline", "write"], cwd=HERE.parent, creationflags=flags,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return back("/drafts")


@app.post("/verify/now")
async def verify_now(request: Request):
    # The always-on PC picks this up on its next run (every 30 min). 0 cancels.
    n = (await form(request)).get("n", "").strip()
    if n.isdigit():
        db.set_setting("verify_now", int(n))
    return back("/")


@app.post("/verify/toggle")
def verify_toggle():
    db.set_setting("verify_enabled", "false" if pipeline_verify.enabled() else "true")
    return back("/")


@app.post("/drafts/approve-all")
def approve_all():
    rows = q("emails").select("contact_id, contacts(notes)").eq("review_status", "pending").execute().data
    # Emails read from handwriting that Claude wasn't sure of are approved one at a time, after a look at the record.
    ids = list({e["contact_id"] for e in rows if not records.unsure(e["contacts"])})
    if ids:
        q("emails").update({"review_status": "approved"}).eq("review_status", "pending").in_("contact_id", ids).execute()
        q("contacts").update({"status": "approved"}).in_("id", ids).execute()
    return back("/drafts")


@app.post("/drafts/{cid}/{action}")
def review_sequence(cid: int, action: str):
    new = {"approve": "approved", "reject": "rejected"}.get(action)
    if not new:
        raise HTTPException(404)
    # Flagged drafts can be rejected but not approved: fix them first (an edit re-runs the checks).
    allowed = ["pending"] if new == "approved" else ["pending", "flagged"]
    q("emails").update({"review_status": new}).eq("contact_id", cid).in_("review_status", allowed).execute()
    if new == "approved":
        db.update("contacts", {"status": "approved"}, id=cid)
    return HTMLResponse("")  # HTMX swaps the sequence out of the queue


@app.post("/emails/{eid}")
async def edit_email(request: Request, eid: int):
    data = await form(request)
    found = db.select("emails", id=eid)
    if not found:
        raise HTTPException(404)
    # Your own edit counts as human-written.
    db.update("emails", {"subject": data.get("subject", ""), "body": data["body"].replace(chr(13), ""), "humanized": True}, id=eid)
    problems = writer.recheck(found[0]["contact_id"])
    msg = "Saved. All checks pass." if not problems else "Saved. Still flagged: " + "; ".join(problems)
    return HTMLResponse(html.escape(msg))


@app.get("/angles")
def angles(request: Request):
    variants = q("variants").select("*").order("created_at", desc=True).execute().data
    stats = optimizer.angle_stats()
    arms = experiment.outcomes("style")
    pb_stats = experiment.outcomes("playbook_id")
    playbooks = q("playbooks").select("*").order("version", desc=True).limit(20).execute().data
    return render(request, "angles.html", variants=variants, stats=lambda vid: stats.get(vid) or optimizer.empty(),
                  shares=optimizer.shares(optimizer.live_angles(), stats), min_sends=optimizer.MIN_SENDS,
                  styles=experiment.STYLES, arms=lambda s: arms.get(s) or experiment.empty(),
                  arm_best=experiment.chance_best({s: arms.get(s) or experiment.empty() for s in experiment.STYLES}),
                  arm_best_reply=experiment.chance_best({s: arms.get(s) or experiment.empty() for s in experiment.STYLES}, "reply"),
                  verdict=experiment.verdict(arms), playbooks=playbooks,
                  pb=lambda pid: pb_stats.get(pid) or experiment.empty(),
                  style_min=int(db.get_setting("style_min_sends") or 300))


@app.post("/playbooks/{pid}/{action}")
def review_playbook(pid: int, action: str):
    """approve: a proposed playbook goes live. reject: it's dropped. restore: an older version goes live again."""
    row = db.select("playbooks", id=pid)
    if not row or action not in ("approve", "reject", "restore"):
        raise HTTPException(404)
    if action == "reject":
        db.update("playbooks", {"status": "rejected"}, id=pid, status="proposed")
    elif row[0]["status"] != "active":
        current = q("playbooks").select("*").eq("status", "active").limit(1).execute().data
        learn.activate(pid, current[0] if current else None)
    return back("/angles")


# ---------- Inbox: replies and inquiries, with their mockups and drafts ----------

INBOX_VIEWS = {"to send": ["ready"], "waiting or failed": ["new", "failed"], "logged": ["no_action"], "done": ["sent", "dismissed"]}


def inbound_running() -> bool:
    r = q("runs").select("started_at, finished_at").eq("job", "inbound").order("started_at", desc=True).limit(1).execute().data
    return bool(r) and not r[0]["finished_at"] and r[0]["started_at"] > ago(minutes=30)


@app.get("/inbox")
def inbox(request: Request):
    view = request.query_params.get("view", "to send")
    rows = (q("inbound").select("*, contacts(full_name, office, jurisdiction, state, contact_type)")
            .in_("status", INBOX_VIEWS.get(view, ["ready"])).order("received_at", desc=True).limit(200).execute().data)
    counts = Counter(r["status"] for r in q("inbound").select("status").execute().data)
    return render(request, "inbox.html", rows=rows, view=view, views=INBOX_VIEWS, running=inbound_running(),
                  counts={v: sum(counts[s] for s in st) for v, st in INBOX_VIEWS.items()},
                  published=mockup.configured(), gmail=bool(os.environ.get("GMAIL_APP_PASSWORD")))


@app.post("/inbox/check")
def inbox_check():
    # Runs on this computer in the background (it needs your Claude login); the result shows under Job health.
    if not inbound_running():
        flags = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
        subprocess.Popen([sys.executable, "-m", "pipeline", "inbound"], cwd=HERE.parent, creationflags=flags,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return back("/inbox")


@app.post("/inbox/{iid}/{action}")
def inbox_action(iid: int, action: str):
    new = {"sent": {"status": "sent"}, "dismiss": {"status": "dismissed"},
           "retry": {"status": "new", "attempts": 0, "error": None}}.get(action)
    if not new:
        raise HTTPException(404)
    db.update("inbound", {**new, "updated_at": datetime.now(timezone.utc).isoformat()}, id=iid)
    return HTMLResponse("") if action != "retry" else back("/inbox?view=waiting%20or%20failed")


@app.post("/angles/{vid}/{action}")
def review_angle(vid: int, action: str):
    new = {"approve": "approved", "reject": "retired"}.get(action)
    if not new:
        raise HTTPException(404)
    db.update("variants", {"status": new}, id=vid, status="proposed")
    return back("/angles")


@app.get("/settings")
def settings_page(request: Request):
    tiers = q("office_tiers").select("*").order("tier").order("id").execute().data
    untiered = Counter((r["office"] or "", r["state"] or "") for r in
                       db.all_rows(q("send_order").select("office, state").is_("office_tier_id", "null").order("id")))
    return render(request, "settings.html", hidden={"verify_used_today", "brave_searches", "instantly_stats_since", "kill_switch_reason"},
                  choices=CHOICES, long_text=LONG_TEXT, saved="saved" in request.query_params, tiers=tiers,
                  untiered=untiered.most_common(100), untiered_total=sum(untiered.values()),
                  tier_error=request.query_params.get("tier_error"))


@app.post("/tiers")
async def save_tiers(request: Request):
    """The whole tier list at once. A blank pattern deletes that row. The database re-tiers every contact."""
    data = await form(request)
    rows, gone = [], []
    for k in sorted({k.split(":", 1)[1] for k in data if ":" in k}):
        pattern, tier, note = (data.get(f"{f}:{k}", "").strip() for f in ("pattern", "tier", "note"))
        if not pattern:
            if k.isdigit():
                gone.append(int(k))
            continue
        if tier not in ("1", "2", "3"):
            return back("/settings?tier_error=" + quote(f"Tier for '{pattern}' must be 1, 2 or 3"))
        rows.append({**({"id": int(k)} if k.isdigit() else {}), "pattern": pattern, "tier": int(tier), "note": note or None})
    try:
        if gone:
            q("office_tiers").delete().in_("id", gone).execute()
        old = [r for r in rows if "id" in r]
        if old:
            q("office_tiers").upsert(old, on_conflict="id").execute()
        new = [r for r in rows if "id" not in r]
        if new:
            q("office_tiers").insert(new).execute()
    except Exception as e:  # e.g. a pattern that isn't a valid Postgres regular expression
        return back("/settings?tier_error=" + quote(str(e)[:300]))
    return back("/settings?saved")


@app.post("/settings")
async def save_settings(request: Request):
    data = await form(request)
    known = {r["key"] for r in db.select("settings")}
    rows = [{"key": k, "value": v.strip()} for k, v in data.items() if k in known]
    if rows:
        db.upsert("settings", rows, on_conflict="key")
    return back("/settings?saved")
