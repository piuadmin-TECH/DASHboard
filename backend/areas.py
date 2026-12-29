"""Which forms there are each month: their constituencies, their AIC and their ZIC.

The Super Admin changes this on the Mapping page at any time. A change also reaches the forms of this month that were
never submitted. A form that was submitted keeps the constituencies it was filled in for.
"""
import json
from pathlib import Path

import rules

# The mapping at the first start: {"Kota": [{"acs": [187]}, {"acs": [188, 189]}]}. "with" names the district whose AIC and
# ZIC get that form. Districts that are not in it have one form. After the first start only the database counts.
FIRST = Path(__file__).parent / "data" / "shared.json"


def names(c):
    return [r["_id"] for r in c.areas.find().sort("_id")]


def new_form(name, period, draft, acs, **more):
    return {"district": name, "period": period, "stage": "draft", "draft": draft, "sent": None, "remarks": {}, "marks": {}, "acs": acs, "version": 1, **more}


def start(c):
    """Makes the mapping once. Forms of this month that were never submitted are replaced by the forms of the mapping."""
    if c.areas.find_one():
        return
    first = json.loads(FIRST.read_text(encoding="utf-8")) if FIRST.exists() else {}
    seats = {(r["district"], r["role"]): r["user_id"] for r in c.seats.find()}
    new = []
    for d in rules.DISTRICTS:
        parts = first.get(d) or [{"acs": rules.ACS[d]}]
        for n, p in enumerate(parts, 1):
            who = {role: next((seats[x, role] for x in (p.get("with"), d) if (x, role) in seats), "") for role in ("AIC", "ZIC")}
            new.append({"name": d if len(parts) == 1 else f"{d} {n}", "acs": p["acs"], **who})
    c.seats.delete_many({})
    _save(c, new)
    _this_month(c, new, {f["name"]: rules.district_of(f["name"]) for f in new if f["name"].endswith(" 1") or f["name"] in rules.ACS})


def check(district, forms):
    """Raises ValueError unless each constituency of the district is on exactly one form."""
    if not forms or any(not f["acs"] for f in forms):
        raise ValueError("Each form needs at least one constituency.")
    if sorted(n for f in forms for n in f["acs"]) != sorted(rules.ACS[district]):
        raise ValueError("Each constituency of the district must be on exactly one form.")


def change(c, district, forms):
    """Replaces the forms of a district. Each has acs, AIC and ZIC, and as name the form it was before, or ""."""
    check(district, forms)
    old = {r["_id"] for r in c.areas.find({"district": district})}
    taken = old | {r["district"] for r in c.forms.find({"period": rules.current_period()}, {"district": 1})}
    numbers = (f"{district} {n}" for n in range(1, 1000))
    free = (name for name in numbers if name not in taken)
    new, before = [], {}
    for f in forms:
        was = f["name"] if f["name"] in old and f["name"] not in before.values() else ""
        name = district if len(forms) == 1 else was if was and was != district else next(free)
        if was:
            before[name] = was
        new.append({**f, "name": name, "acs": sorted(f["acs"])})

    c.areas.delete_many({"district": district})
    c.seats.delete_many({"district": {"$in": list(old)}})
    _save(c, new)
    _this_month(c, new, before, district)


def _save(c, new):
    for f in new:
        c.areas.insert_one({"_id": f["name"], "district": rules.district_of(f["name"]), "acs": f["acs"]})
        for role in ("AIC", "ZIC"):
            if f[role]:
                c.seats.insert_one({"role": role, "district": f["name"], "user_id": f[role]})


def _this_month(c, new, before, district=None):
    """Brings this month's forms in line with the mapping: only those that were never submitted.

    `before` says which form each new one was. `district` limits the change to the forms of that district.
    """
    period = rules.current_period()
    month = {r["district"]: r for r in c.forms.find({"period": period}).sort("district")}
    if not month:
        return  # the forms of a new month are made from the mapping
    waiting = {d: r for d, r in month.items() if r["stage"] == "draft" and not r["sent"] and (not district or rules.district_of(d) == district)}
    covered = {n for d, r in month.items() if d not in waiting and r["sent"] for n in r["acs"]}
    drafts = {d: r["draft"] for d, r in waiting.items()}
    made = []
    for f in new:
        acs = [n for n in f["acs"] if n not in covered]
        if acs and (f["name"] in waiting or f["name"] not in month):  # else this month's report was submitted already
            was = before.get(f["name"])
            made.append((f["name"], was if was in waiting else None, acs))
    if not made:
        return  # everything went to a report that is already submitted: this month's open form stays with its people
    answers = _share_out(drafts, made)
    c.forms.delete_many({"period": period, "district": {"$in": list(waiting)}})
    for name, was, acs in made:
        row = waiting.get(was) or {"remarks": {}, "marks": {}, "version": 0}
        c.forms.insert_one(new_form(name, period, answers[name], acs, remarks=row["remarks"], marks=row["marks"], version=row["version"] + 1))
        if was and was != name:
            for collection in (c.history, c.notifications):
                collection.update_many({"district": was, "period": period}, {"$set": {"district": name}})


def _share_out(drafts, made):
    """Gives each answer to the forms that now have its constituencies. No text is lost: an answer whose constituencies are
    on none of these forms stays with the form it was on, or goes to the first one."""
    blank = rules.blank_answers()
    out = {name: [dict(a) for a in blank] for name, _, _ in made}
    kept = {was: name for name, was, _ in made if was}
    for d in sorted(drafts, key=lambda d: d not in kept):
        for i, a in enumerate(drafts[d]):
            if a == blank[i]:
                continue
            takers = [name for name, _, acs in made if set(a["acs"]) & set(acs)] or [kept.get(d, made[0][0])]
            for name in takers:
                acs, there = next(x[2] for x in made if x[0] == name), out[name][i]
                mine = {**a, "acs": [n for n in a["acs"] if n in acs]}
                if there != blank[i]:  # two forms became one: both texts
                    mine = {**there, "none": there["none"] and a["none"], "acs": sorted({*there["acs"], *mine["acs"]}),
                            "score": a["score"] if there["score"] is None else there["score"], "title": there["title"] or a["title"],
                            "details": "\n".join(filter(None, [there["details"], a["title"] if there["title"] else "", a["details"]]))}
                out[name][i] = mine
    return out
