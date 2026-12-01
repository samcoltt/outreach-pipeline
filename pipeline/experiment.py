"""The personal-vs-generic experiment: which arm each new contact gets, and how each arm is doing.

    python -m pipeline experiment          # the scoreboard: arms, playbooks and angles, with the chance each is best

Arms (stored on emails.style):
  personal  Claude writes the sequence from this contact's own row (name, office, place, next election year).
  generic   One pitch for everyone in the audience, from a pool of GENERIC_POOL versions per angle + playbook.
            Only the first name changes. Written once, reused (cheap on the Claude plan).

Assignment is independent of the angle, so the angle test and this test both use the whole list.
Until every arm has style_min_sends sends, the split is even. After that, each new contact goes to an
arm by Thompson sampling on positive replies (a weighted dice roll: the arm more likely to be better
wins more often), with every arm keeping at least FLOOR of the traffic so the test never stops learning.

Outcomes are per contact: a contact counts as sent once email 1 went out, and as replied / positive /
unsubscribed / bounced if that ever happened on any step.
"""
import math
import random

from pipeline import db

STYLES = ["personal", "generic"]
FLOOR = 0.10          # every arm keeps at least this share once the split starts moving
GENERIC_POOL = 3      # generic versions per angle + playbook + audience, rotated
DRAWS = 4000          # Monte Carlo draws for the "chance it's best" figures
KINDS = ("reply", "positive_reply", "unsubscribe", "bounce", "won")
# Starting belief for every arm: rates around 3%, worth about 30 sends of evidence. Without it, an arm with
# 10 sends and no replies would look as likely to be great as terrible; with it, small samples stay modest.
PRIOR_HIT, PRIOR_MISS = 1, 30
EARLY = 100  # below this many sends in the smaller arm, the verdict says it's too early


def empty() -> dict:
    return {"sends": 0, **{k: 0 for k in KINDS}}


def outcomes(dim: str = "style") -> dict:
    """Per arm of `dim` (style | variant_id | playbook_id): sends and outcomes, one per contact."""
    arm = {}
    for e in db.all_rows(db.client().table("emails").select(f"contact_id, {dim}").eq("step", 1).order("id")):
        if e[dim] is not None:
            arm[e["contact_id"]] = e[dim]
    hits: dict[str, set] = {k: set() for k in ("sent", *KINDS)}
    for e in db.all_rows(db.client().table("events").select("contact_id, type").order("id")):
        if e["contact_id"] in arm and e["type"] in hits:
            hits[e["type"]].add(e["contact_id"])
    out: dict = {}
    for cid, a in arm.items():
        s = out.setdefault(a, empty())
        if cid in hits["sent"]:
            s["sends"] += 1
            for k in KINDS:
                s[k] += cid in hits[k]
            # A positive reply or a win is a reply too, even if the stats job hasn't logged the reply itself yet.
            s["reply"] += cid not in hits["reply"] and (cid in hits["positive_reply"] or cid in hits["won"])
    return out


def rate(s: dict, kind: str = "positive_reply") -> float:
    return s[kind] / s["sends"] if s["sends"] else 0.0


def chance_best(stats: dict, kind: str = "positive_reply", rng=None) -> dict:
    """For each arm, the chance its true rate is the highest, from Beta(1 + hits, 1 + misses) draws."""
    rng = rng or random.Random(0)
    arms = list(stats)
    if not arms:
        return {}
    wins = dict.fromkeys(arms, 0)
    for _ in range(DRAWS):
        draws = {a: rng.betavariate(PRIOR_HIT + stats[a][kind], PRIOR_MISS + stats[a]["sends"] - stats[a][kind]) for a in arms}
        wins[max(draws, key=draws.get)] += 1
    return {a: wins[a] / DRAWS for a in arms}


def needed_per_arm(p1: float, p2: float) -> int | None:
    """Sends per arm to tell p1 from p2 (two-sided 5% significance, 80% power). None when they're equal."""
    if p1 <= 0 and p2 <= 0 or abs(p1 - p2) < 1e-9:
        return None
    pbar = (p1 + p2) / 2
    n = (1.96 * math.sqrt(2 * pbar * (1 - pbar)) + 0.84 * math.sqrt(p1 * (1 - p1) + p2 * (1 - p2))) ** 2 / (p1 - p2) ** 2
    return math.ceil(n)


def choose_style(stats: dict, assigned: dict, min_sends: int, rng=random) -> str:
    """The arm for one new contact. assigned = drafts per arm so far (keeps the warm-up split even)."""
    st = {s: stats.get(s) or empty() for s in STYLES}
    if any(st[s]["sends"] < min_sends for s in STYLES):
        pick = min(STYLES, key=lambda s: (assigned.get(s, 0), STYLES.index(s)))
    elif rng.random() < FLOOR * len(STYLES):
        pick = rng.choice(STYLES)
    else:
        pick = max(STYLES, key=lambda s: rng.betavariate(PRIOR_HIT + st[s]["positive_reply"],
                                                       PRIOR_MISS + st[s]["sends"] - st[s]["positive_reply"]))
    assigned[pick] = assigned.get(pick, 0) + 1
    return pick


def drafted_per_style() -> dict:
    used = {}
    for e in db.client().table("emails").select("style").eq("step", 1).not_.is_("style", "null").execute().data:
        used[e["style"]] = used.get(e["style"], 0) + 1
    return used


def verdict(stats: dict) -> str:
    """One plain sentence on where the experiment stands."""
    p, g = stats.get("personal") or empty(), stats.get("generic") or empty()
    if not p["sends"] or not g["sends"]:
        return "No sends in both arms yet."
    kind = "positive_reply" if p["positive_reply"] + g["positive_reply"] >= 10 else "reply"
    label = "positive replies" if kind == "positive_reply" else "replies (too few positive replies to judge yet)"
    cb = chance_best({"personal": p, "generic": g}, kind)
    lead = max(cb, key=cb.get)
    need = needed_per_arm(rate(p, kind), rate(g, kind))
    small = min(p["sends"], g["sends"])
    more = "" if not need else f" A firm call needs about {need:,} sends per arm; the smaller arm has {small:,}."
    call = "Too early to call." if small < EARLY else f"{cb[lead]:.0%} chance {lead} is better."
    return f"On {label}: personal {rate(p, kind):.1%} vs generic {rate(g, kind):.1%}. {call}{more}"


def report() -> str:
    lines = []
    for dim, title in (("style", "Arms"), ("playbook_id", "Playbooks"), ("variant_id", "Angles")):
        stats = outcomes(dim)
        cb = chance_best(stats)
        lines.append(f"{title}:")
        for a, s in sorted(stats.items(), key=lambda kv: str(kv[0])):
            lines.append(f"  {a}: {s['sends']} sent, {s['reply']} replies ({rate(s, 'reply'):.1%}), "
                         f"{s['positive_reply']} positive ({rate(s):.1%}), {s['unsubscribe']} unsubs; "
                         f"{cb.get(a, 0):.0%} chance best")
    lines.append(verdict(outcomes("style")))
    return "\n".join(lines)
