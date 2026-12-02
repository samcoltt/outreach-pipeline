"""Draft, humanize and check a 3-email sequence per contact. Runs locally (needs your Claude login).

    python -m pipeline write                 # up to today's daily_draft_limit
    python -m pipeline write --limit 5
    python -m pipeline write --contact 123   # one contact, even before its email is verified
    python -m pipeline write --writer ollama

Each contact gets an experiment arm (pipeline/experiment.py): 'personal' (written from their own row) or
'generic' (a pooled pitch for everyone, only the first name changes). Every draft follows the active
writing playbook (pipeline/learn.py), and records its arm and playbook so replies can be traced back.

Drafts that pass every check are saved as 'pending' for review (or 'approved' if auto_approve is on).
Drafts that fail are saved as 'flagged' with the reasons, and never reach the review queue as-is.
If Claude hits your Pro usage limit mid-run, the run stops; the remaining contacts wait for the next
run. Ollama is used only if you pick it by hand (--writer ollama, or the writer setting).
"""
import json
import re
import shutil
import subprocess
import tempfile
from datetime import date, datetime
from pathlib import Path
from string import Template

import httpx

from pipeline import db, experiment, learn, optimizer
from pipeline.sources import now

PROMPT = Template((Path(__file__).parent / "prompt.md").read_text(encoding="utf-8"))
WORD_LIMITS = {1: 120, 2: 80, 3: 80}
TITLE = "Founder, Capital Web Designs"
TAGLINE = "Websites for local candidates and officeholders"
OPT_OUT = "Not interested? Reply \"no thanks\" and I won't email you again."  # instantly.opt_out() acts on those replies
SITE = "capitalwebdesigners.com"
HUMANIZE = ("\n\nBefore you answer, run the humanizer:humanizer skill on your draft (the subject and all three emails) "
            "and apply its edits, while still following every rule above. Then output only the JSON.")
TYPE_TEXT = {"candidate": "candidate in an upcoming election", "officeholder": "current officeholder"}
GENERIC_NAME = "FIRSTNAME"  # stands in for the first name in a generic template
STYLE_RULES = {
    "personal": ("Write this for this one person. Use their office and where they serve in email 1, and the year their seat is "
                 "next on the ballot if it's listed. The subject may name their town or office. You may say how a site could help "
                 "someone in that kind of office, as a possibility, never as a fact or statistic about them or their district."),
    "generic": ("This exact text goes to many people, so it must fit any of them. Don't mention any office, place, state, "
                "district, year or date. The only personal detail is the first name. Keep it specific about what I offer."),
}
STATE_NAMES = {"IL": "Illinois", "WI": "Wisconsin", "TX": "Texas", "NC": "North Carolina", "WA": "Washington",
               "VA": "Virginia", "LA": "Louisiana", "KY": "Kentucky", "IN": "Indiana"}
# The site is personal or campaign: never imply a government endorsement or that public money pays for it.
PUBLIC = re.compile(r"public (funds|money|dollars)|taxpayer|tax dollars|(city|county|town|district|office|school|government) "
                    r"(funds|budget|money|account)|official (city|county|town|government|state) (web)?site|"
                    r"\bendorse|\bon behalf of the (city|county|town|state|district)|approved by the (city|county|state)", re.I)
# We don't know who has a site, so a draft must never say or imply that they don't.
NO_SITE = re.compile(r"(don'?t|do not|doesn'?t|does not|never) (yet )?(have|had|own|got) (a |an |any )?(own |personal |campaign )?"
                     r"(web ?site|site|web presence|online presence)|\bno (web ?site|site|web presence|online presence)\b|"
                     r"without (a |an |any )?(web ?site|site|web presence)|(haven'?t|have not|hasn'?t) (got |built |set up )?(a |an )?(web ?site|site)|"
                     r"lack(s|ing)? (a |an )?(web ?site|site)|(couldn'?t|could not|can'?t|cannot) find (a |an |any |your )?(web ?site|site)", re.I)
SPAM = ["act now", "limited time", "urgent", "guarantee", "risk-free", "risk free", "100%", "click here", "buy now",
        "no obligation to", "winner", "congratulations", "cash", "cheap", "best price", "once in a lifetime",
        "dear friend", "amazing", "incredible", "skyrocket", "game-changer", "game changer", "don't miss", "hurry"]
# Capitalized words that aren't claims about anyone.
COMMON = set("""I I'm I'd I'll I've Hi Hello Thanks Thank Capital Web Designs January February March April May June July
August September October November December Monday Tuesday Wednesday Thursday Friday Saturday Sunday If""".split())
LINK = re.compile(r"(https?://|www\.)\S+|\b[\w-]+\.(com|org|net|gov|us|io|co|info|biz|site|app)\b", re.I)
ADDRESS = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\(?\b\d{3}\)?[ .-]\d{3}[ .-]\d{4}\b")


class UsageLimit(Exception):
    """Claude Pro usage limit reached."""


class Writer:
    """Provider interface. write() returns ({"subject": str, "emails": [str, str, str]}, humanized)."""
    name = ""

    def write(self, prompt: str) -> tuple[dict, bool]:
        raise NotImplementedError


def parse(text: str) -> dict:
    seq = json.loads(text[text.index("{"):text.rindex("}") + 1])
    if not (isinstance(seq.get("subject"), str) and isinstance(seq.get("emails"), list) and len(seq["emails"]) == 3
            and all(isinstance(e, str) and e.strip() for e in seq["emails"])):
        raise ValueError(f"writer returned the wrong shape: {text[:200]}")
    return seq


def claude(prompt: str, tools: str = "Skill", events: list | None = None) -> str:
    """One headless `claude -p` call on your Pro plan; returns its final text. tools="" allows no tools at all."""
    exe = shutil.which("claude")
    if not exe:
        raise RuntimeError("claude isn't on PATH")
    p = subprocess.run([exe, "-p", "--tools", tools, *(["--allowedTools", tools] if tools else []),
                        "--output-format", "stream-json", "--verbose", "--no-session-persistence", "--strict-mcp-config",
                        "--settings", '{"disableAllHooks": true}'],
                       input=prompt, capture_output=True, text=True, encoding="utf-8", timeout=900,
                       cwd=tempfile.gettempdir())  # neutral folder: don't load this repo's CLAUDE.md
    out = [json.loads(line) for line in p.stdout.splitlines() if line.startswith("{")]
    if events is not None:
        events += out
    result = next((e for e in out if e.get("type") == "result"), None)
    if not result or result.get("is_error"):
        why = (result or {}).get("result") or p.stderr or p.stdout
        if re.search(r"usage limit|limit reached|rate.?limit|429|out of (extra )?usage", why or "", re.I):
            raise UsageLimit(why[:300])
        raise RuntimeError(f"claude -p failed: {(why or '')[:300]}")
    return result["result"]


class ClaudeCodeWriter(Writer):
    """`claude -p` on your Pro plan. Its only tool is Skill, so it can run the humanizer and nothing else."""
    name = "claude"

    def write(self, prompt):
        events = []
        text = claude(prompt + HUMANIZE, events=events)
        humanized = any(b.get("type") == "tool_use" and "humanizer" in json.dumps(b.get("input"))
                        for e in events if e.get("type") == "assistant" for b in e["message"]["content"])
        return parse(text), humanized


class OllamaWriter(Writer):
    """Local fallback. The humanizer skill's own instructions are applied as a second pass."""
    name = "ollama"
    URL = "http://localhost:11434/api/generate"

    def __init__(self, model: str):
        self.model = model

    def ask(self, prompt: str) -> str:
        r = httpx.post(self.URL, timeout=1800, json={"model": self.model, "prompt": prompt, "stream": False,
                                                     "format": "json", "options": {"num_ctx": 16384}})
        r.raise_for_status()
        return r.json()["response"]

    def write(self, prompt):
        draft = parse(self.ask(prompt))
        skill = next(iter(sorted(Path.home().glob(".claude/plugins/cache/humanizer/humanizer/*/SKILL.md"))), None)
        if not skill:
            return draft, False
        text = self.ask(f"{skill.read_text(encoding='utf-8')}\n\n---\nApply the instructions above to this email "
                        f"sequence. Change wording only: keep every fact, and keep following these rules:\n\n{prompt}"
                        f"\n\nThe draft:\n{json.dumps(draft)}\n\nReturn only the JSON, same shape.")
        return parse(text), True


def make_writer(name: str, settings: dict) -> Writer:
    return OllamaWriter(settings.get("ollama_model") or "llama3.2:3b") if name == "ollama" else ClaudeCodeWriter()


# ---------- building the prompt and the sent text ----------

def facts(c: dict) -> dict:
    held = c["contact_type"] == "officeholder"
    rows = {"Name": c["full_name"], "First name": c.get("first_name"), ("Holds" if held else "Running for"): c.get("office"),
            "Where": c.get("jurisdiction"), "State": STATE_NAMES.get(c.get("state"), c.get("state")),
            "Type": TYPE_TEXT.get(c["contact_type"]),
            ("Won the election on" if held else "Election date"): c.get("election_date"),
            # only when the term length is published; the exact date is approximate, so only the year
            "Seat is next on the ballot in": held and (c.get("next_election") or "")[:4]}
    # Whether they have a website is unknown (no website check), so it's never a fact for the writer.
    return {k: v for k, v in rows.items() if v}


def first_name(c: dict) -> str:
    return c.get("first_name") or c["full_name"].split()[0]


def build_prompt(c: dict, angle: dict, settings: dict, style: str = "personal", playbook: str = "") -> str:
    """style: personal (this contact's facts) or generic (c is just {"contact_type": ...}; FIRSTNAME stands in for the name)."""
    if style == "generic":
        rows, first = {"First name": GENERIC_NAME, "Type": TYPE_TEXT[c["contact_type"]]}, GENERIC_NAME
    else:
        rows, first = facts(c), first_name(c)
    return PROMPT.substitute(
        sender_name=settings["sender_name"], facts="\n".join(f"- {k}: {v}" for k, v in rows.items()),
        angle_name=angle["name"], angle_prompt=angle["angle_prompt"], offer_text=settings["offer_text"],
        style_rule=STYLE_RULES[style], playbook=playbook.strip() or "(nothing learned yet)", first_name=first,
        limit1=WORD_LIMITS[1], limit2=WORD_LIMITS[2], limit3=WORD_LIMITS[3])


# ---------- the generic arm: a small pool of templates, written once ----------

def generic_template(angle: dict, audience: str, playbook: dict, w: "Writer", settings: dict, slot: int) -> tuple[dict, bool]:
    """The pooled generic sequence for this angle + playbook + audience + slot; written by Claude the first time."""
    q = (db.client().table("generic_templates").select("*").eq("variant_id", angle["id"]).eq("audience", audience).eq("slot", slot))
    q = q.eq("playbook_id", playbook["id"]) if playbook.get("id") else q.is_("playbook_id", "null")
    if row := q.limit(1).execute().data:
        return {"subject": row[0]["subject"], "emails": row[0]["emails"]}, row[0]["humanized"]
    seq, humanized = w.write(build_prompt({"contact_type": audience}, angle, settings, "generic", playbook.get("body", "")))
    if not all(GENERIC_NAME in e for e in seq["emails"]):
        raise ValueError("generic template lost the FIRSTNAME placeholder")
    db.insert("generic_templates", {"variant_id": angle["id"], "playbook_id": playbook.get("id"), "audience": audience,
                                    "slot": slot, "subject": seq["subject"], "emails": seq["emails"],
                                    "humanized": humanized, "writer": w.name})
    return seq, humanized


def fill(seq: dict, first: str) -> dict:
    return {"subject": seq["subject"].replace(GENERIC_NAME, first), "emails": [e.replace(GENERIC_NAME, first) for e in seq["emails"]]}


def signature(settings: dict) -> str:
    return f"{settings['sender_name']}\n{TITLE}\n{TAGLINE}\n{SITE}\n\nCapital Web Designs · {settings['footer_address']}\n{OPT_OUT}"


# ---------- automated checks ----------

def numbers(text: str) -> set[str]:
    return {n.lstrip("0") or "0" for n in re.findall(r"\d+(?:\.\d+)?", text.replace(",", ""))}


def proper_nouns(text: str) -> set[str]:
    """Capitalized words that aren't starting a sentence or a line."""
    out = set()
    for m in re.finditer(r"\b[A-Z][\w'’-]*", text):
        before = text[:m.start()].rstrip(" \t")
        if before and before[-1] not in ".!?:\n\"“(":
            out.add(re.sub(r"['’]s?$", "", m.group(0)))
    return out


def check_email(step: int, subject: str, body: str, allowed: str, settings: dict, humanized: bool) -> dict:
    problems = []
    sig = "\n" + signature(settings)
    main, _, tail = body.partition("\n" + settings["sender_name"] + "\n" + TITLE)
    if sig.strip() not in body:
        problems.append("signature, footer address or opt-out line missing or changed")
    words = len(main.split())
    if words > WORD_LIMITS[step]:
        problems.append(f"{words} words, over the {WORD_LIMITS[step]} limit")
    if LINK.search(main) or ADDRESS.search(main):
        problems.append("link, email address or phone number in the body")
    if any(m.group(0).lower() != SITE for m in LINK.finditer(tail)):
        problems.append(f"a link other than {SITE} in the signature")
    text = f"{subject}\n{main}"
    spam = [w for w in SPAM if w in text.lower()] + (["exclamation marks"] if text.count("!") > 1 else [])
    if spam:
        problems.append("spam words: " + ", ".join(spam))
    if step == 1 and not subject.strip():
        problems.append("no subject")
    if re.match(r"\s*(re|fwd?)\s*:", subject, re.I):
        problems.append("fake Re:/Fwd: subject")
    if new := numbers(text) - numbers(allowed):
        problems.append("numbers not in the contact row or settings: " + ", ".join(sorted(new)))
    known = set(re.findall(r"[\w'’-]+", allowed.lower()))
    if new := sorted(w for w in proper_nouns(text) - COMMON if w.lower() not in known):
        problems.append("names not in the contact row or settings: " + ", ".join(new))
    if NO_SITE.search(text):
        problems.append("says or implies they have no website: " + NO_SITE.search(text).group(0))
    if PUBLIC.search(text):
        problems.append("implies a government endorsement or public money: " + PUBLIC.search(text).group(0))
    if not humanized:
        problems.append("not humanized")
    return {"words": words, "limit": WORD_LIMITS[step], "problems": problems}


def allowed_text(c: dict, angle: dict | None, settings: dict) -> str:
    return " ".join(str(v) for v in [*facts(c).values(), c.get("jurisdiction"), c.get("office"), settings["sender_name"],
                                     settings["offer_text"], (angle or {}).get("angle_prompt"), (angle or {}).get("name"), PROMPT.template])


def recheck(contact_id: int) -> list[str]:
    """Re-run the checks after an edit. A flagged sequence that now passes moves to pending. Returns problems."""
    settings = {r["key"]: r["value"] for r in db.select("settings")}
    c = db.select("contacts", id=contact_id)[0]
    emails = (db.client().table("emails").select("*").eq("contact_id", contact_id)
              .in_("review_status", ["pending", "flagged"]).order("step").execute().data)
    if not emails:
        return []
    angle = (db.select("variants", id=emails[0]["variant_id"]) or [None])[0] if emails[0]["variant_id"] else None
    allowed, problems = allowed_text(c, angle, settings), []
    for e in emails:
        checks = check_email(e["step"], e["subject"] or "", e["body"], allowed, settings, e["humanized"])
        problems += checks["problems"]
        db.update("emails", {"checks": checks}, id=e["id"])
    db.client().table("emails").update({"review_status": "flagged" if problems else "pending"}).eq("contact_id", contact_id) \
        .in_("review_status", ["pending", "flagged"]).execute()
    return problems


# ---------- the run ----------

def drafted_today() -> int:
    midnight = datetime.now().astimezone().replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    return db.client().table("emails").select("id", count="exact").eq("step", 1).gte("created_at", midnight).limit(1).execute().count or 0


def todo(n: int, contact: int | None) -> list[dict]:
    # The send queue, top first (the send_order view: Washington last, officeholders, tier, smallest race...).
    q = db.client().table("send_order").select("*")
    if contact:
        rows = q.eq("id", contact).neq("verify_status", "invalid").execute().data
        if rows and db.select("emails", contact_id=contact):
            raise RuntimeError(f"contact {contact} already has drafts")
        return rows
    rows = (q.eq("status", "new").in_("verify_status", ["valid", "catch_all"])
            .order("queue_rank").limit(n * 3 + 50).execute().data)
    blocked = {r["email"].lower() for r in db.all_rows(db.client().table("do_not_contact").select("email").order("email"))}
    return [c for c in rows if c["email"].lower() not in blocked][:n]


def save(c: dict, angle: dict, seq: dict, humanized: bool, writer: str, settings: dict,
         style: str = "personal", playbook_id: int | None = None) -> bool:
    allowed, tail = allowed_text(c, angle, settings), "\n\n" + signature(settings)
    rows = []
    for step, text in enumerate(seq["emails"], 1):
        subject, body = (seq["subject"].strip() if step == 1 else ""), text.strip() + tail
        rows.append({"contact_id": c["id"], "variant_id": angle["id"], "step": step, "subject": subject, "body": body,
                     "humanized": humanized, "writer": writer, "style": style, "playbook_id": playbook_id,
                     "checks": check_email(step, subject, body, allowed, settings, humanized)})
    ok = not any(r["checks"]["problems"] for r in rows)
    auto = ok and settings.get("auto_approve") == "true"
    for r in rows:
        r["review_status"] = "approved" if auto else "pending" if ok else "flagged"
    db.insert("emails", rows)
    db.update("contacts", {"status": "approved" if auto else "drafted"}, id=c["id"])
    return ok


def run(limit: int | None = None, contact: int | None = None, writer: str | None = None) -> str:
    settings = {r["key"]: r["value"] for r in db.select("settings")}
    missing = [k for k in ("sender_name", "footer_address", "offer_text") if not (settings.get(k) or "").strip()]
    angles = optimizer.live_angles()
    problem = (f"Fill in {', '.join(missing)} on the Settings page first (every email needs them)" if missing
               else None if angles else "Approve at least one angle on the Angles page first")
    if problem:  # logged as a failed run, so a scheduled write that can't start still shows on Overview
        db.insert("runs", {"job": "write", "finished_at": now(), "ok": False, "summary": problem})
        raise RuntimeError(problem)
    room = max(int(settings.get("daily_draft_limit") or 0) - drafted_today(), 0)
    n = 1 if contact else min(limit or room, room)
    w = make_writer(writer or settings.get("writer") or "claude", settings)
    playbook = learn.active()
    style_on = (settings.get("style_experiment") or "on") == "on"
    style_stats = experiment.outcomes("style") if style_on else {}
    style_used = experiment.drafted_per_style()
    min_style = int(settings.get("style_min_sends") or 300)
    stats, used = optimizer.angle_stats(), {}
    for e in db.client().table("emails").select("variant_id").eq("step", 1).not_.is_("variant_id", "null").execute().data:
        used[e["variant_id"]] = used.get(e["variant_id"], 0) + 1

    run_id = db.insert("runs", {"job": "write", "summary": "running"})[0]["id"]
    done = flagged = failed = 0
    notes = []
    try:
        for c in todo(n, contact) if n else []:
            fits = [a for a in angles if a.get("audience") in (None, c["contact_type"])]  # candidate vs officeholder angles
            if not fits:
                notes.append(f"{c['full_name']}: no approved {c['contact_type']} angle")
                continue
            angle = optimizer.choose(fits, stats, used)
            style = experiment.choose_style(style_stats, style_used, min_style) if style_on else "personal"
            try:
                if style == "generic":
                    slot = (style_used["generic"] - 1) % experiment.GENERIC_POOL
                    template, humanized = generic_template(angle, c["contact_type"], playbook, w, settings, slot)
                    seq = fill(template, first_name(c))
                else:
                    seq, humanized = w.write(build_prompt(c, angle, settings, "personal", playbook["body"]))
            except UsageLimit as e:  # stop rather than fall back: drafts only come from Claude
                notes.append(f"stopped: Claude Pro usage limit hit after {done} drafts; run again once it resets ({e})")
                break
            except (ValueError, RuntimeError, subprocess.TimeoutExpired, httpx.HTTPError) as e:
                failed += 1
                notes.append(f"{c['full_name']}: {e!r}"[:200])
                print(f"   {c['full_name']}: failed, {e!r}"[:200], flush=True)
                continue
            done += 1
            ok = save(c, angle, seq, humanized, w.name, settings, style, playbook["id"])
            flagged += not ok
            print(f"{done}. {c['full_name']} ({angle['name']}, {style}, playbook v{playbook['version']}, {w.name})"
                  f"{'' if ok else ' FLAGGED'}", flush=True)
        summary = (f"{done} sequences written ({flagged} flagged), {failed} failed, daily limit room was {room}"
                   + ("; " + "; ".join(notes) if notes else ""))
        db.update("runs", {"finished_at": now(), "ok": True, "summary": summary[:1000]}, id=run_id)
        return summary
    except Exception as e:
        db.update("runs", {"finished_at": now(), "ok": False, "summary": repr(e)[:500]}, id=run_id)
        raise
