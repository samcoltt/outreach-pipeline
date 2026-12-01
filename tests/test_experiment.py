"""Experiment + learner + generic arm, offline (no database writes, no Claude). Run: python -m tests.test_experiment"""
import random

from pipeline import experiment, learn, writer

SETTINGS = {"sender_name": "Sam", "footer_address": "PO Box 1, Springfield, IL 62701", "offer_text": "First 10 clients get 20% off.",
            "auto_approve": "false"}
CONTACT = {"id": 0, "full_name": "Jane Smith", "first_name": "Jane", "office": "Town Council Member", "jurisdiction": "Town of Cary",
           "state": "NC", "contact_type": "officeholder", "election_date": "2023-11-07", "next_election": "2027-11-02"}
ANGLE = {"id": 0, "name": "Free homepage mockup", "angle_prompt": "Offer a free mockup of a personal homepage."}


def s(sends, positive, reply=None):
    return {**experiment.empty(), "sends": sends, "positive_reply": positive, "reply": positive if reply is None else reply}


def split(stats, n=4000, min_sends=300):
    assigned, rng = {}, random.Random(2)
    for _ in range(n):
        experiment.choose_style(stats, assigned, min_sends, rng)
    return {k: round(v / n, 2) for k, v in assigned.items()}


def main():
    got = split({"personal": s(100, 9), "generic": s(500, 1)})
    assert got == {"personal": 0.5, "generic": 0.5}, got
    print("Until both arms have 300 sends the split is even, whatever the early numbers say:", got)

    got = split({"personal": s(1500, 45), "generic": s(1500, 15)})
    assert got["personal"] >= 0.85 and got["generic"] >= 0.09, got
    print("A clear winner gets most new contacts, and the other keeps at least ~10%:", got)

    got = split({"personal": s(400, 8), "generic": s(400, 8)})
    assert 0.4 <= got["personal"] <= 0.6, got
    print("A tie stays close to even:", got)

    cb = experiment.chance_best({"a": s(1000, 40), "b": s(1000, 20)})
    assert cb["a"] > 0.98, cb
    n = experiment.needed_per_arm(0.03, 0.045)
    assert 2300 <= n <= 2700, n
    print(f"Chance-best works ({cb['a']:.0%}); telling 3% from 4.5% needs about {n:,} sends per arm.")
    v = experiment.verdict({"personal": s(600, 3, 24), "generic": s(600, 2, 15)})
    assert "replies (too few positive" in v and "personal" in v, v
    print("Verdict:", v)

    # The baseline playbook passes the learner's own guard; bad ones don't.
    v1 = learn.V1.read_text(encoding="utf-8")
    assert learn.check_body(v1) == [], learn.check_body(v1)
    for bad in ("- Mention they have no website yet.", "- Add a link to www.example.com", "- Use Re: in the subject",
                "- Say it can be paid with public funds.", "Use urgency."):
        assert learn.check_body(bad), bad
    print("Playbook v1 passes the guard; playbooks that break the rules are rejected.")

    personal = writer.build_prompt(CONTACT, ANGLE, SETTINGS, "personal", v1)
    assert "Town of Cary" in personal and "2027" in personal and "Worth a look?" in personal and "Hi Jane," in personal
    generic = writer.build_prompt({"contact_type": "officeholder"}, ANGLE, SETTINGS, "generic", v1)
    assert "Cary" not in generic and "Jane" not in generic and "Hi FIRSTNAME," in generic and "current officeholder" in generic
    assert "$" not in generic.replace("$sender", ""), "unfilled template slot"
    print("Personal prompts carry the contact's facts; generic prompts carry none, only FIRSTNAME.")

    template = {"subject": "a site of your own", "emails": [
        "Hi FIRSTNAME,\n\nI'm Sam. I build personal websites for local officeholders. Want me to put together a free mockup with your name on it?",
        "Hi FIRSTNAME,\n\nThe mockup takes me a day and costs you nothing. Want one?",
        "Hi FIRSTNAME,\n\nLast note from me. If a site isn't on your list, no problem."]}
    seq = writer.fill(template, "Jane")
    assert all(e.startswith("Hi Jane,") for e in seq["emails"])
    allowed = writer.allowed_text(CONTACT, ANGLE, SETTINGS)
    for step, body in enumerate(seq["emails"], 1):
        p = writer.check_email(step, seq["subject"] if step == 1 else "", body + "\n\n" + writer.signature(SETTINGS),
                               allowed, SETTINGS, True)["problems"]
        assert p == [], (step, p)
    print("A filled generic template passes every writer check.")
    print("PASS")


if __name__ == "__main__":
    main()
