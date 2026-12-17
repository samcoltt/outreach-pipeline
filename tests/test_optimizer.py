"""Step 8 done-when: allocation on simulated data, and a fake bounce spike trips the kill switch in a dry run.
Run: python -m tests.test_optimizer"""
import random
from datetime import datetime, timedelta, timezone

import httpx

from pipeline import db, instantly, optimizer


def share(angles, stats, n=5000):
    assigned, rng = {}, random.Random(1)
    for _ in range(n):
        optimizer.choose(angles, stats, assigned, rng)
    return {a["name"]: round(assigned.get(a["id"], 0) / n, 2) for a in angles}


def s(sends, positive):
    return {**optimizer.empty(), "sends": sends, "positive_reply": positive}


def main():
    A, B, C = ({"id": i, "name": n} for i, n in enumerate("ABC", 1))
    got = share([A, B, C], {1: s(90, 9), 2: s(100, 1)})
    assert all(0.32 <= v <= 0.34 for v in got.values()), got
    print("Before 150 sends, every angle gets an even share:", got)

    got = share([A, B, C], {1: s(400, 24), 2: s(400, 4), 3: s(0, 0)})
    assert 0.68 <= got["A"] <= 0.72 and got["C"] > got["B"], got
    print("After 150: the best gets ~70%, and the untested challenger beats the proven loser:", got)

    got = share([A, B], {1: s(400, 4), 2: s(400, 24)})
    assert 0.68 <= got["B"] <= 0.72, got
    print("If a challenger overtakes, it becomes the best:", got)

    assert optimizer.trip_reason(200, 4, 0) is None and optimizer.trip_reason(200, 5, 0)
    assert optimizer.trip_reason(30, 10, 0) is None, "too few sends to judge"
    assert optimizer.trip_reason(200, 0, 3) and optimizer.trip_reason(200, 0, 2) is None
    print("Limits: >2% bounces over the last 200 sends, or >1% unsubscribes (at least 3).")

    c = db.insert("contacts", {"full_name": "Optimizer Test", "contact_type": "candidate"})[0]
    t = datetime.now(timezone.utc) + timedelta(days=1)  # newest events, so they fill the 200-send window
    rows = [{"contact_id": c["id"], "type": "sent", "occurred_at": (t + timedelta(seconds=i)).isoformat()} for i in range(200)]
    rows += [{"contact_id": c["id"], "type": "bounce", "occurred_at": (t + timedelta(seconds=300 + i)).isoformat()} for i in range(8)]
    before = db.get_setting("kill_switch")
    zones = [instantly.setting_key(k, z) for k in ("valid", "catch_all") for z in instantly.ZONES]
    saved = {k: db.get_setting(k) for k in ("kill_switch", "kill_switch_reason", *zones)}
    try:
        db.insert("events", rows)
        verdict = optimizer.guard(dry_run=True)
        print(verdict)
        assert "WOULD TRIP" in verdict and "4.0%" in verdict, verdict
        assert db.get_setting("kill_switch") == before, "a dry run must change nothing"
        print("A fake bounce spike trips the kill switch in a dry run, and nothing changed.")

        paused = []
        instantly._http = httpx.Client(base_url=instantly.API, transport=httpx.MockTransport(
            lambda r: paused.append(r.url.path) or httpx.Response(200, json={"id": "x"})))
        for k, v in {**dict.fromkeys(zones, ""), "instantly_campaign_main": "camp-main", "instantly_campaign_catchall": "camp-low", "kill_switch": "off"}.items():
            db.set_setting(k, v)
        print(optimizer.guard())
        assert db.get_setting("kill_switch") == "on" and sorted(paused) == ["/api/v2/campaigns/camp-low/pause",
                                                                           "/api/v2/campaigns/camp-main/pause"], paused
        print("For real (fake Instantly): both campaigns paused, kill_switch=on, reason saved for the Overview alert.")
    finally:
        db.delete("contacts", id=c["id"])  # events cascade
        for k, v in saved.items():
            db.set_setting(k, v or "")
    print("PASS")


if __name__ == "__main__":
    main()
