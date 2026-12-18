"""2026 holiday send plan for the Instantly campaigns.

    python holiday_2026.py december   # Dec 16-18 only: 5 inboxes at 10/day, campaigns end after Dec 18
    python holiday_2026.py january    # Jan 5 on: all 8 inboxes start at 10/day, end date cleared, campaigns started;
                                      # then the stats job's ramp steps them up to 30/day by Jan 12 while healthy

The December end date is set in Instantly itself, so the pause happens even if this PC is off.
"january" first re-checks everyone loaded but not emailed yet (pipeline recheck); if that fails, nothing starts.
It runs from the "Outreach resume Jan 5" scheduled task (or by hand).
"""
import sys

from dotenv import load_dotenv

load_dotenv()
from pipeline import instantly as I  # noqa: E402

LATE = {"samuel@capitalwebdesignersstudio.com", "samuel@capitalwebdesignershq.com", "samuel@capitalwebdesignersco.com"}
PER_INBOX = 10
PLAN = {"december": ("2026-12-16", "2026-12-19"),  # end on Saturday: no sends then anyway, so Friday is safely included
        "january": ("2027-01-05", None)}


def apply(mode: str):
    start, end = PLAN[mode]
    if mode == "january":
        print(I.recheck())  # raises on an error, so campaigns never start on old checks
    s = I.settings()
    accounts = [a["email"] for a in I.call("GET", "/accounts", params={"limit": 100})["items"]
                if a["email"].lower() not in I.NO_SEND]
    inboxes = [e for e in accounts if mode == "january" or e not in LATE]
    if mode == "january":
        I.db.set_setting("ramp_start", start)  # instantly.ramp takes it from here
    for e in inboxes:
        I.call("PATCH", f"/accounts/{e}", json={"daily_limit": PER_INBOX})
    for cid in I.campaigns(s).values():
        c = I.call("GET", f"/campaigns/{cid}")
        sched = {**c["campaign_schedule"], "start_date": start, "end_date": end}
        I.call("PATCH", f"/campaigns/{cid}", json={"email_list": inboxes, "campaign_schedule": sched})
        if s.get("kill_switch") == "on" or s.get("instantly_enabled") != "true":
            print(f"{c['name']}: set up, NOT started (kill switch on or instantly_enabled off)")
            continue
        I.call("POST", f"/campaigns/{cid}/activate")
        print(f"{c['name']}: {len(inboxes)} inboxes, {start} to {end or 'open'}, started")


if __name__ == "__main__":
    apply(sys.argv[1] if len(sys.argv) > 1 else "")
