"""Copies everything from the version that kept its data in SQLite or PostgreSQL into MongoDB. Used once.

  python move_to_mongodb.py alphanode.db               an SQLite file
  python move_to_mongodb.py postgresql://...           a PostgreSQL address. First: pip install "psycopg[binary]"

It writes into the database of MONGODB_URL, which must have no people in it yet. The old database is only read. Start the
last version before this one once with the old database, so that its tables are up to date. Everyone signs in again.
"""
import json
import sqlite3
import sys
from pathlib import Path

import db

JSON = {"areas": ("acs",), "forms": ("draft", "sent", "remarks", "marks", "acs"), "approved_forms": ("answers",),
        "reopened_forms": ("answers",), "summaries": ("draft", "problems")}
KEY = {"users": "id", "areas": "name", "history": "id", "reopened_forms": "id", "notifications": "id", "activity": "id"}
YES_NO = ("active", "must_change", "seen")
TABLES = ("users", "areas", "seats", "forms", "history", "approved_forms", "reopened_forms", "notifications", "summaries", "activity")


def document(table, row):
    out = {k: v for k, v in row.items() if k != "email"}  # only the office version had emails
    for column in JSON.get(table, ()):
        out[column] = json.loads(out[column]) if out[column] else None
    for column in YES_NO:
        if column in out:
            out[column] = bool(out[column])
    return {"_id": out.pop(KEY[table]), **out} if table in KEY else out


def read(source):
    """{table: documents}. A table that the old version did not have yet is empty."""
    if source.startswith(("postgres://", "postgresql://")):
        import psycopg
        from psycopg.rows import dict_row
        with psycopg.connect(source, row_factory=dict_row) as con:
            con.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
            there = {r["table_name"] for r in con.execute("SELECT table_name FROM information_schema.tables WHERE table_schema=current_schema()")}
            return {t: [document(t, r) for r in con.execute(f"SELECT * FROM {t}")] for t in TABLES if t in there}
    con = sqlite3.connect(Path(source).resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    try:
        con.execute("BEGIN")
        there = {r["name"] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {t: [document(t, dict(r)) for r in con.execute(f"SELECT * FROM {t}")] for t in TABLES if t in there}
    finally:
        con.close()


def move(source):
    old = read(source)
    if not old.get("users") or not old.get("areas") or any(len(f["draft"]) != 18 or not f["acs"] for f in old["forms"] if len(f["period"]) == 7):
        raise SystemExit("Start the last version before this one once with the old database, then try again.")
    db.init()
    with db.tx() as c:
        if c.users.find_one():
            raise SystemExit("There are people in this MongoDB database already, so nothing was changed.")
        for table, rows in old.items():
            collection = getattr(c, table)
            collection.delete_many({})
            if rows:
                collection.insert_many(rows)
                if type(rows[0].get("_id")) is int:
                    c.counters.update_one({"_id": table}, {"$set": {"n": max(r["_id"] for r in rows)}}, upsert=True)
        db.add_new_topics(c)  # the old version had 18
    return {table: len(rows) for table, rows in old.items()}


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    try:
        print("Copied: " + ", ".join(f"{n} {table}" for table, n in move(sys.argv[1]).items()))
    finally:
        db.close()
