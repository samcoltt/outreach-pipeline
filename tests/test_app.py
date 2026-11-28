"""Dashboard smoke test against your real Supabase. Run: python -m tests.test_app"""
from fastapi.testclient import TestClient

from app.web import app
from pipeline import db

c = TestClient(app)


def main():
    for path in ["/", "/contacts", "/contacts?status=new&state=il", "/sources", "/drafts", "/angles", "/settings"]:
        r = c.get(path)
        assert r.status_code == 200, f"{path} -> {r.status_code}: {r.text[:300]}"
    print("All pages load.")

    old = db.get_setting("daily_draft_limit")
    try:
        r = c.post("/settings", data={"daily_draft_limit": "31", "not_a_setting": "x"})
        assert r.status_code == 200 and db.get_setting("daily_draft_limit") == "31"
        assert db.get_setting("not_a_setting") is None
        print("Settings save.")
    finally:
        db.set_setting("daily_draft_limit", old)

    r = c.post("/settings", data={"kill_switch": "on"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403 and db.get_setting("kill_switch") != "on"
    print("Cross-site posts blocked.")

    row = db.insert("contacts", {"full_name": "Drawer Test", "contact_type": "candidate", "email": "drawer-test@example.com"})[0]
    try:
        assert "Drawer Test" in c.get("/contacts").text
        assert "Drawer Test" in c.get(f"/contacts/{row['id']}").text
        db.insert("emails", {"contact_id": row["id"], "step": 1, "subject": "Hi", "body": "word " * 10})
        assert "10 / 120 words" in c.get("/drafts").text
        c.post(f"/drafts/{row['id']}/approve")
        assert db.select("emails", contact_id=row["id"])[0]["review_status"] == "approved"
        assert db.select("contacts", id=row["id"])[0]["status"] == "approved"
        print("Contacts, drawer and draft approval work.")
    finally:
        db.delete("contacts", id=row["id"])  # emails cascade
    print("PASS")


if __name__ == "__main__":
    main()
