"""Office tiers and send order, against your real Supabase. Inserts a few test contacts and deletes them.
Run: python -m tests.test_tiers"""
from pipeline import db

ROWS = [  # (name, office, jurisdiction, state, votes) -> expected tier
    ("Tier Test Fire", "Commissioner Position 2", "Grays Fire District 5", "NC", 50, 3),
    ("Tier Test Sheriff", "Sheriff", "Accomack County", "VA", 9000, 2),
    ("Tier Test Mayor Big", "Mayor", "City of Clearwater", "NC", 5000, 1),  # "water" inside a word: still tier 1
    ("Tier Test Mayor Small", "Town of Leggett Commissioner", "Town of Leggett", "LA", 40, 1),
    ("Tier Test WA Mayor", "Mayor", "City of Soap Lake", "WA", 10, 1),
    ("Tier Test Odd", "Chief of Police", "Village of Creola", "LA", 30, 2),  # matches nothing: tier 2, needs a tier
]


def main():
    base = {"contact_type": "officeholder", "email_check": "pass", "term_end": "2099-12-31", "next_election": "2098-11-03",
            "election_date": "2025-11-04", "verify_status": "unverified"}
    rows = db.insert("contacts", [{**base, "full_name": n, "first_name": n.split()[2], "office": o, "jurisdiction": j, "state": s,
                                   "email": f"tiertest{i}@gmail.com", "jurisdiction_votes": v}
                                  for i, (n, o, j, s, v, _) in enumerate(ROWS)])
    try:
        got = {r["full_name"]: r for r in db.client().table("contacts").select("full_name, office_tier, office_tier_id")
               .in_("id", [r["id"] for r in rows]).execute().data}
        for n, *_, tier in ROWS:
            assert got[n]["office_tier"] == tier, (n, got[n])
        assert got["Tier Test Odd"]["office_tier_id"] is None, "unmatched offices are flagged as needing a tier"
        print("Tiers assigned on insert (highest matching tier wins, unmatched = 2 and flagged).")

        order = [r["full_name"] for r in db.client().table("send_order").select("full_name, queue_rank")
                 .in_("id", [r["id"] for r in rows]).order("queue_rank").execute().data]
        assert order == ["Tier Test Mayor Small", "Tier Test Mayor Big", "Tier Test Odd", "Tier Test Sheriff",
                         "Tier Test Fire", "Tier Test WA Mayor"], order
        print("Send order: tier, then smallest race; Washington last.")
        print("PASS")
    finally:
        db.client().table("contacts").delete().in_("id", [r["id"] for r in rows]).execute()


if __name__ == "__main__":
    main()
