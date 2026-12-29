"""Keeps every submitted form as an Excel file too:

  backend/excel/<period>/<district>.xlsx      one form
  backend/excel/<period>/all-districts.xlsx   every submitted form of that month

<period> is a month such as 2026-12, or a date for forms from the weekly version.
The files are written again each time a form moves. The database stays the master copy.
The online version skips them, as its server has no permanent disk. Downloads never use these files.
"""
import logging
import os
import threading
from pathlib import Path

import db
import export
import rules

_lock = threading.Lock()


def folder():
    return Path(os.environ.get("ALPHANODE_EXCEL") or Path(__file__).parent / "excel")


def _write(path, forms, period):
    temporary = path.with_suffix(".tmp")
    temporary.write_bytes(export.to_excel(forms, period))
    os.replace(temporary, path)


def save(period, districts=None):
    """Writes the files of these districts (or all) and the month's combined file."""
    if db.online():
        return
    try:
        with _lock:
            with db.tx(read=True) as c:
                history = {}
                for h in c.history.find({"period": period}).sort("_id"):
                    history.setdefault(h["district"], []).append(h)
                forms = [{"district": r["district"], "whole": rules.district_of(r["district"]), "acs": r["acs"], "stage": r["stage"], "answers": r["sent"],
                          "remarks": r["remarks"], "history": history.get(r["district"], [])}
                         for r in c.forms.find({"period": period, "sent": {"$ne": None}}).sort("district")]
            place = folder() / period
            place.mkdir(parents=True, exist_ok=True)
            by_district = {f["district"]: f for f in forms}
            for d in by_district if districts is None else districts:
                if d in by_district:
                    _write(place / f"{d}.xlsx", [by_district[d]], period)
                else:  # the form was removed
                    (place / f"{d}.xlsx").unlink(missing_ok=True)
            _write(place / "all-districts.xlsx", forms, period)
    except OSError as e:
        # For example the file is open in Excel on Windows. The form itself is already saved.
        logging.getLogger("uvicorn.error").warning("Excel file not updated: %s", e)


def fill_gaps():
    """At start: writes the months that have submitted forms but no Excel files yet."""
    if db.online():
        return
    with db.tx(read=True) as c:
        periods = c.forms.distinct("period", {"sent": {"$ne": None}})
    for period in periods:
        if not (folder() / period / "all-districts.xlsx").exists():
            save(period)
