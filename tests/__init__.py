"""Tests run against the live database. Any job run they log (the `runs` table) is deleted when the test exits,
so the dashboard's job history only shows real runs."""
import atexit

from pipeline import db

_run_ids: list = []
_insert = db.insert


def _tracked_insert(table, rows):
    out = _insert(table, rows)
    if table == "runs":
        _run_ids.extend(r["id"] for r in out)
    return out


@atexit.register
def _drop_test_runs():
    if _run_ids:
        db.client().table("runs").delete().in_("id", _run_ids).execute()


db.insert = _tracked_insert
