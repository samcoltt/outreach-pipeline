"""Round-trip check against your real Supabase. Run: python -m tests.test_db"""
from pipeline import db

TABLES = ["sources", "contacts", "variants", "emails", "events", "do_not_contact", "settings", "runs"]


def main():
    for t in TABLES:
        db.select(t, limit=1)  # fails loudly if a table is missing
    print(f"All {len(TABLES)} tables found.")

    assert db.get_setting("daily_draft_limit") is not None, "settings not seeded; re-run the migration"

    row = db.insert("contacts", {
        "full_name": "Test Person", "first_name": "Test", "office": "School Board",
        "jurisdiction": "Testville", "state": "IL", "contact_type": "candidate",
        "email": "test-delete-me@example.com",
    })[0]
    try:
        back = db.select("contacts", id=row["id"])
        assert back and back[0]["email"] == "test-delete-me@example.com"
        assert back[0]["status"] == "new" and back[0]["verify_status"] == "unverified"
        print(f"Inserted and read back contact {row['id']}.")
    finally:
        db.delete("contacts", id=row["id"])
    assert not db.select("contacts", id=row["id"])
    print("Deleted it. PASS")


if __name__ == "__main__":
    main()
