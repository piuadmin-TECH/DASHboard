"""The activity record: who signed in, downloaded reports or changed people, and when.

The moves of a form are in the collection history. Everything else that matters later is written here, in the same
transaction as the change itself, and is never edited. Passwords and report text are never written.
"""
from datetime import datetime

import rules

PAGE = 100


def add(c, user_id, action, detail=""):
    c.add("activity", [{"at": datetime.now(rules.IST).isoformat(timespec="seconds"), "user_id": user_id, "action": action, "detail": detail[:500]}])


def page(c, before=0):
    """The newest entries, or those older than the entry `before`."""
    rows = c.activity.find({"_id": {"$lt": before}} if before else {}).sort("_id", -1).limit(PAGE)
    return [{"id": r.pop("_id"), **r} for r in rows]


def last_backup(c):
    row = c.activity.find_one({"action": "backup"}, sort=[("_id", -1)])
    return row["at"] if row else None
