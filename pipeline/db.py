"""Tiny Supabase helper. Every table goes through the same few functions.

    db.select("contacts", state="IL")
    db.insert("contacts", {"full_name": "...", "contact_type": "candidate"})
    db.update("contacts", {"status": "queued"}, id=5)
    db.delete("contacts", id=5)
    db.get_setting("daily_draft_limit")
"""
import os
from functools import cache

from dotenv import load_dotenv
from supabase import Client, create_client

load_dotenv()


@cache
def client() -> Client:
    url, key = os.environ.get("SUPABASE_URL"), os.environ.get("SUPABASE_SERVICE_KEY")
    if not url or not key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SERVICE_KEY in .env (see .env.example)")
    return create_client(url, key)


def _filtered(query, filters):
    for col, val in filters.items():
        query = query.eq(col, val)
    return query


def select(table: str, limit: int = 1000, **filters) -> list[dict]:
    # ponytail: one page of up to 1000 rows (Supabase's cap); add paging when a table outgrows it
    return _filtered(client().table(table).select("*"), filters).limit(limit).execute().data


def all_rows(query, page: int = 1000) -> list[dict]:
    """Every row of a select query, fetched 1000 at a time (Supabase's per-request cap)."""
    out = []
    while True:
        batch = query.range(len(out), len(out) + page - 1).execute().data
        out += batch
        if len(batch) < page:
            return out


def insert(table: str, rows: dict | list[dict]) -> list[dict]:
    return client().table(table).insert(rows).execute().data


def upsert(table: str, rows: dict | list[dict], on_conflict: str) -> list[dict]:
    return client().table(table).upsert(rows, on_conflict=on_conflict).execute().data


def update(table: str, fields: dict, **filters) -> list[dict]:
    if not filters:
        raise ValueError("update() needs a filter, e.g. id=5, so it can't change every row")
    return _filtered(client().table(table).update(fields), filters).execute().data


def delete(table: str, **filters) -> list[dict]:
    if not filters:
        raise ValueError("delete() needs a filter, e.g. id=5, so it can't wipe a table")
    return _filtered(client().table(table).delete(), filters).execute().data


def get_setting(key: str, default: str | None = None) -> str | None:
    rows = select("settings", key=key)
    return rows[0]["value"] if rows else default


def set_setting(key: str, value) -> None:
    upsert("settings", {"key": key, "value": str(value)}, on_conflict="key")
