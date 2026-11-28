"""Writer checks + saving, with a fake writer (no Claude usage). Run: python -m tests.test_writer"""
from pipeline import db, writer

SETTINGS = {"sender_name": "Sam", "footer_address": "PO Box 1, Springfield, IL 62701", "offer_text": "First 10 clients get 20% off.",
            "auto_approve": "false"}
CONTACT = {"id": 0, "full_name": "Jane Smith", "first_name": "Jane", "office": "School Board Member",
           "jurisdiction": "Naperville CUSD 203", "state": "IL", "contact_type": "candidate", "election_date": "2027-04-06",
           "has_good_website": False}
ANGLE = {"id": 0, "name": "Free homepage mockup", "angle_prompt": "Offer a free mockup of their campaign homepage."}
GOOD = ("Hi Jane,\n\nI'm Sam. I build websites for local candidates, and I saw you're running for the Naperville CUSD 203 "
        "board in April. Could I make you a free mockup of a campaign homepage? No cost, and you can just look at it.\n\n"
        "Would that be useful?")


def problems(body, step=1, subject="quick idea for your campaign", humanized=True):
    allowed = writer.allowed_text(CONTACT, ANGLE, SETTINGS)
    return writer.check_email(step, subject, body + "\n\n" + writer.signature(SETTINGS), allowed, SETTINGS, humanized)["problems"]


def main():
    assert problems(GOOD) == [], problems(GOOD)
    assert any("over the 80" in p for p in problems(GOOD + " more" * 40, step=2))
    assert any("link" in p for p in problems(GOOD + " See capitalwebdesigners.com/demo."))
    assert any("numbers" in p for p in problems(GOOD + " Sites like this get 40% more donors."))
    assert any("names" in p for p in problems(GOOD + " Mayor Pekau likes our work."))
    assert any("spam" in p for p in problems(GOOD + " Act now, it's a limited time deal."))
    assert any("Re:" in p for p in problems(GOOD, subject="Re: your campaign"))
    assert problems(GOOD, humanized=False) == ["not humanized"]
    allowed = writer.allowed_text(CONTACT, ANGLE, SETTINGS)
    assert writer.check_email(1, "hi", GOOD, allowed, SETTINGS, True)["problems"], "missing footer must be flagged"
    assert writer.parse('Sure!\n{"subject": "s", "emails": ["a", "b", "c"]}')["emails"] == ["a", "b", "c"]
    print("Checks catch links, invented numbers and names, spam, fake Re:, missing footer, word limits.")

    prompt = writer.build_prompt(CONTACT, ANGLE, SETTINGS)
    assert "Naperville CUSD 203" in prompt and "20% off" in prompt
    print("Prompt carries the contact's facts and the offer.")

    c = db.insert("contacts", {"full_name": "Writer Test", "first_name": "Writer", "contact_type": "candidate",
                               "email": "writer-test@gmail.com", "office": "Mayor", "jurisdiction": "Springfield"})[0]
    try:
        seq = {"subject": "a mockup for your campaign",
               "emails": ["Hi Writer,\n\nI build campaign sites. Want a free homepage mockup for your Springfield race?",
                          "Hi Writer,\n\nThe mockup offer stands. Want one?", "Hi Writer,\n\nLast note from me. Good luck."]}
        assert writer.save(c, ANGLE | {"id": None}, seq, True, "fake", SETTINGS)
        rows = db.client().table("emails").select("*").eq("contact_id", c["id"]).order("step").execute().data
        assert [r["review_status"] for r in rows] == ["pending"] * 3 and rows[0]["subject"] and not rows[1]["subject"]
        assert rows[2]["body"].endswith(writer.OPT_OUT) and db.select("contacts", id=c["id"])[0]["status"] == "drafted"
        print("Passing drafts are saved as pending with the footer; contact moves to drafted.")
        db.delete("emails", contact_id=c["id"])
        seq["emails"][0] += " Visit www.example.com"
        assert not writer.save(c, ANGLE | {"id": None}, seq, True, "fake", SETTINGS)
        rows = db.client().table("emails").select("review_status").eq("contact_id", c["id"]).execute().data
        assert {r["review_status"] for r in rows} == {"flagged"}, rows
        print("Failing drafts are saved as flagged, not pending.")
    finally:
        db.delete("contacts", id=c["id"])  # emails cascade
    print("PASS")


if __name__ == "__main__":
    main()
