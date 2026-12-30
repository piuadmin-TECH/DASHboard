"""Clears the test data and sets the people and the mapping of IDI_DB. Runs once, on the computer that has the database
address (the same .alphanode.env as dev.py and backup.py).

  python reset_to_idi_db.py MAPPING.json            only shows what it would delete and make. Changes nothing
  python reset_to_idi_db.py MAPPING.json --apply    does it, after you type DELETE. Take a backup first (backup.py)

MAPPING.json is made from the Users and AC_Master tabs of IDI_DB. It holds the logins with their company emails, so it
is kept outside the project and never uploaded with the code.

What it deletes: every form, report, approved report, reopened report, move of a form, notification, summary and open
sign-in, the mapping, and every login except ADM-01. What it keeps: ADM-01 with its password and email, and the activity
record, which only grows. It then adds one entry there that says the reset was done.

What it makes: one login for each person in the file, with their email for Google sign-in and an unknown random
password, so they sign in with Google. Vacant posts get no login: their forms show nobody yet. The forms of this
month are made, empty, the next time anyone opens the app.
"""
import argparse
import json
import sys
from collections import Counter

import activity
import auth
import db
import rules

KEEP = "ADM-01"
CLEARED = ("forms", "history", "approved_forms", "reopened_forms", "notifications", "summaries", "sessions", "areas", "seats")
ROLES = ("AIC", "ZIC", "GM", "Super Admin")


def load(path):
    """The mapping file, checked. Raises SystemExit with the reason."""
    m = json.loads(open(path, encoding="utf-8").read())
    problems = []
    forms = m["forms"]
    if sorted(forms) != rules.DISTRICTS:
        problems.append("The districts are not the app's 41 districts.")
    for d, fs in forms.items():
        if sorted(n for f in fs for n in f["acs"]) != sorted(rules.ACS.get(d, [])):
            problems.append(f"{d}: each constituency must be on exactly one form.")
    if sorted(n for fs in forms.values() for f in fs for n in f["acs"]) != list(range(1, 201)):
        problems.append("Not every constituency from 1 to 200 is there exactly once.")
    logins = {u["id"]: u for u in m["logins"]}
    if len(logins) != len(m["logins"]) or KEEP in logins:
        problems.append(f"A login is there twice, or the file has {KEEP}.")
    emails = [u["email"] for u in m["logins"]]
    if len(set(emails)) != len(emails) or any(not e.endswith("@alphanc.in") for e in emails):
        problems.append("Every login needs its own @alphanc.in email.")
    for u in m["logins"]:
        if u["role"] not in ROLES:
            problems.append(f"{u['id']}: unknown role {u['role']}.")
    for d, fs in forms.items():
        for f in fs:
            for role in ("AIC", "ZIC"):
                if f[role] and logins.get(f[role], {}).get("role") != role:
                    problems.append(f"{f['name']}: {f[role]} is not an {role} login of the file.")
    if problems:
        raise SystemExit("The mapping file is not right:\n  " + "\n  ".join(problems))
    return m


def plan(c, m):
    """What would go and what would come, as lines of text, and the problems that stop --apply."""
    lines, stop = [], []
    keep = c.users.find_one({"_id": KEEP})
    if not keep:
        stop.append(f"There is no {KEEP} in this database. Nothing will be done.")
    else:
        lines.append(f"Kept: {KEEP} ({keep['role']}), email {keep.get('email') or 'none yet'}.")
        if keep["role"] != "Super Admin" or not keep["active"]:
            stop.append(f"{KEEP} is not an active Super Admin. Nothing will be done.")
        clash = [u["id"] for u in m["logins"] if keep.get("email") and u["email"] == keep["email"]]
        if clash:
            stop.append(f"The email of {KEEP} is also on {', '.join(clash)} in the file.")
    lines.append("")
    lines.append("Deleted:")
    for name in CLEARED:
        lines.append(f"  {name:16} {c[name].count_documents({})}")
    for name, key in (("forms", "period"), ("approved_forms", "period")):
        months = Counter(r[key] for r in c[name].find({}, {key: 1}))
        if months:
            lines.append(f"  {name} by month: " + ", ".join(f"{p} {n}" for p, n in sorted(months.items())))
    gone = list(c.users.find({"_id": {"$ne": KEEP}}, {"role": 1, "email": 1, "active": 1}).sort("_id"))
    lines.append(f"  logins           {len(gone)}" + (": " + ", ".join(f"{u['_id']} ({u['role']})" for u in gone) if gone else ""))
    lines.append(f"Kept as it is: activity, {c.activity.count_documents({})} entries, plus one for this reset.")
    lines.append("")
    by_role = Counter(u["role"] for u in m["logins"])
    lines.append(f"Made: {len(m['logins'])} logins (" + ", ".join(f"{n} {r}" for r, n in sorted(by_role.items())) + "), each with its email:")
    held = {}
    for fs in m["forms"].values():
        for f in fs:
            for role in ("AIC", "ZIC"):
                if f[role]:
                    held.setdefault(f[role], []).append(f"{f['name']} ({len(f['acs'])})")
    for u in m["logins"]:
        lines.append(f"  {u['id']:11} {u['role']:11} {u['post']:9} {', '.join(held.get(u['id'], [])) or 'all forms'}")
    n = sum(len(fs) for fs in m["forms"].values())
    no_aic = [f["name"] for fs in m["forms"].values() for f in fs if not f["AIC"]]
    no_zic = [f["name"] for fs in m["forms"].values() for f in fs if not f["ZIC"]]
    lines.append(f"Forms: {n}, for all 200 constituencies.")
    lines.append(f"  with no AIC (vacant post), {len(no_aic)}: {', '.join(no_aic)}")
    lines.append(f"  with no ZIC (vacant post), {len(no_zic)}: {', '.join(no_zic)}")
    lines.append(f"Vacant posts, no login: {', '.join(m['vacant'])}")
    return lines, stop


def apply(c, m):
    for name in CLEARED:
        c[name].delete_many({})
    c.users.delete_many({"_id": {"$ne": KEEP}})
    for u in m["logins"]:  # a random password nobody knows: they sign in with Google
        c.users.insert_one(auth.new_user(u["id"], u["role"], auth.hash_password(auth.temporary_password()), must_change=True, email=u["email"]))
    for fs in m["forms"].values():
        for f in fs:
            c.areas.insert_one({"_id": f["name"], "district": rules.district_of(f["name"]), "acs": f["acs"]})
            for role in ("AIC", "ZIC"):
                if f[role]:
                    c.seats.insert_one({"role": role, "district": f["name"], "user_id": f[role]})
    activity.add(c, KEEP, "reset_to_idi_db", f"test data cleared; {len(m['logins'])} logins and {sum(len(fs) for fs in m['forms'].values())} forms from {m['source']}")


class _Names:
    """c["forms"] as well as c.forms."""

    def __init__(self, c):
        self.c = c

    def __getitem__(self, name):
        return getattr(self.c, name)

    def __getattr__(self, name):
        return getattr(self.c, name)


def main(argv=None):
    p = argparse.ArgumentParser(description="Clear the test data and set the mapping of IDI_DB")
    p.add_argument("mapping", help="the mapping file made from IDI_DB")
    p.add_argument("--apply", action="store_true", help="really do it, after typing DELETE")
    args = p.parse_args(argv)
    m = load(args.mapping)
    print(f"Database: {db.database().name}\n")
    with db.tx(read=True) as c:
        lines, stop = plan(_Names(c), m)
    print("\n".join(lines))
    if stop:
        sys.exit("\n" + "\n".join(stop))
    if not args.apply:
        print("\nNothing was changed. Run again with --apply to do it.")
        return
    if input("\nThis cannot be undone. Have you taken a backup? Type DELETE to go on: ").strip() != "DELETE":
        sys.exit("Stopped. Nothing was changed.")
    with db.tx() as c:
        apply(_Names(c), m)
    print("Done. Everyone signs in with Google. Open the app once so that this month's forms are made.")


if __name__ == "__main__":
    try:
        main()
    finally:
        db.close()
