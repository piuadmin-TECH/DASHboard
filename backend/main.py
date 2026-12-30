"""AlphaNode API. Run from this folder:  python -m uvicorn main:app --port 8000"""
import hmac
import os
import re
from contextlib import asynccontextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request, Response
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

import activity
import areas
import auth
import db
import drafts
import export
import google_login
import rules
import store
import summary

DIST = (Path(__file__).parent.parent / "frontend" / "dist").resolve()
HTTPS = os.environ.get("ALPHANODE_HTTPS") == "1"
# Only the online test version has this secret. Every page then says that it is a test.
TEST = bool(os.environ.get("DEMO_SECRET"))


@asynccontextmanager
async def lifespan(_):
    db.init()
    store.fill_gaps()
    yield
    db.close()


app = FastAPI(title="AlphaNode", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware("http")
async def protect(request: Request, call_next):
    # Another website cannot add this header, so it cannot send changes in a signed-in person's name.
    if request.method not in ("GET", "HEAD") and request.headers.get("x-alphanode") != "1":
        return JSONResponse({"detail": "Request refused."}, 403)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["X-Robots-Tag"] = "noindex"
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


# ---------- helpers

def now():
    return datetime.now(rules.IST).isoformat(timespec="seconds")


def ensure_period(c):
    """At the start of a month every form of the mapping is made, empty."""
    period = rules.current_period()
    if not c.forms.find_one({"period": period}):
        c.forms.insert_many([areas.new_form(r["_id"], period, rules.blank_answers(), r["acs"]) for r in c.areas.find()])


def in_scope(user, district):
    # The same answer for "not yours" and "does not exist".
    if district not in user["scope"]:
        raise HTTPException(404, "Form not found.")


def get_row(c, district, period):
    row = c.forms.find_one({"district": district, "period": period})
    if not row:
        raise HTTPException(404, "Form not found.")
    return row


class Holders(dict):
    """Who has each form now, as {"AIC": id, "ZIC": id}. A form of an earlier mapping shows everyone who has a part of its district."""

    def of(self, name):
        if name in self:
            return self[name]
        people = [who for other, who in sorted(self.items()) if rules.district_of(other) == rules.district_of(name)]
        return {role: ", ".join(dict.fromkeys(who[role] for who in people if role in who)) for role in ("AIC", "ZIC")}


def seats(c):
    out = Holders({name: {} for name in areas.names(c)})
    for r in c.seats.find():
        out.setdefault(r["district"], {})[r["role"]] = r["user_id"]
    return out


def visible(row, role, notes, unfinished=()):
    """A remark or a decision on a topic is shown to other people only once the form has moved on.
    unfinished: the topics on which the Super Admin, who can write at every stage, is not finished."""
    stage = row["stage"]
    if role == "Super Admin":
        return notes
    hidden = {who for who, stages in rules.HOLDS.items() if stage in stages}  # still being written
    if role == "AIC" and stage not in ("returned_aic", "approved", "rejected"):
        hidden = {"ZIC", "GM", "Admin"}
    hidden.discard(role)
    return {i: {w: t for w, t in r.items() if w not in hidden and not (w == "Admin" and int(i) in unfinished)} for i, r in notes.items()}


def notify(c, district, period, stage, action, user, note, at):
    """Tells everyone who works on this form: its AIC and ZIC, and each GM or Super Admin who acted on it."""
    people = {p for ids in seats(c).of(district).values() for p in ids.split(", ") if p}
    acted = c.history.distinct("user_id", {"district": district, "period": period})
    people |= {u["_id"] for u in c.users.find({"_id": {"$in": acted}, "role": {"$in": ["GM", "Super Admin"]}})}
    if stage == "gm":  # it is now waiting for a GM
        people |= {u["_id"] for u in c.users.find({"role": "GM", "active": True})}
    c.add("notifications", [{"user_id": p, "district": district, "period": period, "action": action, "by_id": user["id"],
                             "by_role": rules.tag(user["role"]), "note": note, "at": at, "seen": False} for p in sorted(people - {user["id"]})])


MOVE = {"_id": 0, "user_id": 1, "role": 1, "action": 1, "note": 1, "at": 1}  # what is shown of a line of the history


def moves(c, period):
    """The history of every form of a month, in one trip to the database."""
    out = {}
    for h in c.history.find({"period": period}, {**MOVE, "district": 1}).sort("_id"):
        out.setdefault(h.pop("district"), []).append(h)
    return out


def form_view(c, row, user, holders, live=True, past=None):
    """What this person may see: the AIC's working copy, or the copy last sent.

    The AIC and the Super Admin see the working copy while the AIC has the form. In lists (live=False)
    the Super Admin gets the sent copy if there is one, so the dashboard matches the GM's.
    past: what moves() gives, when there are many forms to show.
    """
    role, stage = user["role"], row["stage"]
    with_aic = stage in rules.HOLDS["AIC"]
    working = with_aic and (role == "AIC" or role == "Super Admin" and (live or not row["sent"]))
    text = row["draft"] if working else row["sent"]
    h = c.history.find({"district": row["district"], "period": row["period"]}, MOVE).sort("_id") if past is None else past.get(row["district"], [])
    who = holders.of(row["district"])
    marks = rules.get_marks(row["marks"])
    return {"district": row["district"], "whole": rules.district_of(row["district"]), "acs": row["acs"], "period": row["period"], "stage": row["stage"], "version": row["version"],
            "answers": text, "remarks": visible(row, role, row["remarks"], marks["open"]),
            "marks": visible(row, role, marks["points"], marks["open"]), "fix": marks["fix"], "locked": rules.locked(role, stage, marks),
            "can_mark": rules.can_mark(role, stage),
            "done": sum(map(rules.is_done, row["draft"])) if with_aic else None,  # only the number, not the text
            "sent": bool(row["sent"]), "can_edit": stage in rules.HOLDS[role], "actions": rules.actions_for(role, stage),
            "history": list(h), "aic": who.get("AIC") or None, "zic": who.get("ZIC") or None}


reader = auth.needs("AIC", "ZIC", "GM", "Super Admin")
admin = auth.needs("Super Admin")

# ---------- sign-in


class SignIn(BaseModel):
    id: str = Field(max_length=40)
    password: str = Field(max_length=200)


class GoogleSignIn(BaseModel):
    credential: str = Field(max_length=4096)  # the ID token that Google's button gives the page


class NewPassword(BaseModel):
    current: str = Field(max_length=200)
    new: str = Field(max_length=200)


@app.post("/api/sign-in")
def sign_in(body: SignIn, response: Response):
    try:
        token = auth.sign_in(body.id, body.password)
    except auth.Locked as e:
        raise HTTPException(401, f"This account is locked after 5 wrong tries. Try again in {e.minutes} minute{'s' * (e.minutes > 1)}.")
    if not token:
        raise HTTPException(401, "The username or password is wrong. Press Show to check what you typed. Five wrong tries lock the account for 15 minutes.")
    response.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_SECONDS, httponly=True, samesite="strict", secure=HTTPS)
    return {"ok": True}


@app.get("/api/sign-in/options")
def sign_in_options():
    """What the sign-in page shows. Open to everyone: a client ID is not a secret."""
    return {"google_client_id": google_login.client_id() or None, "google_domain": google_login.domain()}


@app.post("/api/sign-in/google")
def sign_in_google(body: GoogleSignIn, response: Response):
    """Also the way in for the phone app later: it sends the same ID token."""
    try:
        email = google_login.check(body.credential)
    except google_login.Refused as e:
        auth.LOG.info("Google sign-in refused: %s", e.reason)
        if e.wrong_domain:
            raise HTTPException(401, f"Use your @{google_login.domain()} Google account.")
        raise HTTPException(401, "Google could not confirm this sign-in. Try again, or sign in with your username and password.")
    try:
        token = auth.google_sign_in(email)
    except auth.NotListed:
        raise HTTPException(401, f"{email} is not on the staff list yet. Ask the Super Admin to add it to your account.")
    except auth.TurnedOff:
        raise HTTPException(401, "Your account is turned off. Ask the Super Admin.")
    response.set_cookie(auth.COOKIE, token, max_age=auth.SESSION_SECONDS, httponly=True, samesite="strict", secure=HTTPS)
    return {"ok": True}


@app.post("/api/sign-out")
def sign_out(request: Request, response: Response):
    with db.tx() as c:
        token = auth.token_hash(request.cookies.get(auth.COOKIE, ""))
        who = c.sessions.find_one_and_delete({"_id": token})
        if who:
            activity.add(c, who["user_id"], "sign_out")
    response.delete_cookie(auth.COOKIE)
    return {"ok": True}


@app.post("/api/password")
def change_password(body: NewPassword, request: Request, user=Depends(auth.signed_in)):
    if len(body.new) < 10:
        raise HTTPException(422, "Use at least 10 characters.")
    if body.new == body.current:
        raise HTTPException(422, "Choose a different password.")
    with db.tx() as c:
        row = c.users.find_one({"_id": user["id"]})
        if not auth.check_password(body.current, row["password"]):
            raise HTTPException(422, "The current password is wrong.")
        c.users.update_one({"_id": user["id"]}, {"$set": {"password": auth.hash_password(body.new), "must_change": False}})
        c.sessions.delete_many({"user_id": user["id"], "_id": {"$ne": auth.token_hash(request.cookies[auth.COOKIE])}})
        activity.add(c, user["id"], "password_changed")
    return {"ok": True}


@app.get("/api/me")
def me(user=Depends(auth.signed_in)):
    with db.tx() as c:
        ensure_period(c)
        forms = areas.names(c)
        periods = sorted(c.forms.distinct("period"), key=lambda p: (p[:7], -len(p), p), reverse=True)  # a month before its old weeks
    user = {k: v for k, v in user.items() if k != "scope"}
    return {**user, "tag": rules.tag(user["role"]), "periods": periods, "topics": rules.TOPICS, "stages": rules.STAGES,
            "zones": rules.ZONES, "hindi": rules.HINDI, "constituencies": rules.GEO["constituencies"],
            "forms": forms}


# ---------- forms

@app.get("/api/forms")
def list_forms(period: str, user=Depends(reader)):
    with db.tx(read=True) as c:
        holders, past = seats(c), moves(c, period)
        rows = c.forms.find({"period": period}).sort("district")
        return [form_view(c, r, user, holders, False, past) for r in rows if r["district"] in user["scope"]]


@app.get("/api/forms/{district}")
def one_form(district: str, period: str, user=Depends(reader)):
    in_scope(user, district)
    with db.tx(read=True) as c:
        return form_view(c, get_row(c, district, period), user, seats(c))


class Save(BaseModel):
    version: int
    topics: int = 0  # how many topics the open page knows, so a page from before a change cannot mix them up
    answers: dict[int, Any] = {}
    remarks: dict[int, str] = {}
    marks: dict[int, Literal["ok", "back", ""]] = {}  # approve or return one topic, or take that back


@app.patch("/api/forms/{district}")
def save_form(district: str, period: str, body: Save, user=Depends(reader)):
    """Saves some answers, remarks and decisions on topics for the person who has the form now."""
    in_scope(user, district)
    role = user["role"]
    if role == "AIC" and (body.remarks or body.marks):
        raise HTTPException(403, "Your role cannot do this.")
    if body.topics != len(rules.TOPICS):
        raise HTTPException(422, "The form has two new points, 18 and 19. Reload this page to go on. Your typing is kept on this device.")
    if any(i not in range(len(rules.TOPICS)) for i in [*body.answers, *body.remarks, *body.marks]):
        raise HTTPException(422, "Unknown topic.")
    with db.tx() as c:
        row = get_row(c, district, period)
        if row["version"] != body.version:
            raise HTTPException(409, "Someone else changed this form. Reload to see the latest copy.")
        if row["stage"] not in rules.HOLDS[role]:
            raise HTTPException(409, "This form is no longer open for your changes.")
        column = "draft" if row["stage"] in rules.HOLDS["AIC"] else "sent"
        answers, remarks = row[column], row["remarks"]
        marks, me = rules.get_marks(row["marks"]), rules.tag(role)
        fixed = set(rules.locked(role, row["stage"], marks)) & {*body.answers, *body.marks}
        if fixed:
            raise HTTPException(422, f"Point {_numbers(fixed)} was not returned, so it cannot be changed.")
        if body.marks and not rules.can_mark(role, row["stage"]):
            raise HTTPException(409, "This form is no longer open for your changes.")
        try:
            for i, raw in body.answers.items():
                new = rules.clean_answer(raw, row["acs"])
                if new != {k: v for k, v in answers[i].items() if k in new}:  # the others have not seen this text yet
                    kept = marks["points"].pop(str(i), {}).get(me)
                    if kept and (kept == "back" or rules.is_done(new)):
                        marks["points"][str(i)] = {me: kept}
                if role != "AIC":  # say who changed it, and keep what the AIC wrote beside the change
                    old = {k: v for k, v in answers[i].items() if k not in ("original", "edited_by")}
                    if new == answers[i].get("original"):
                        pass  # back to the AIC's own answer
                    elif new == old:
                        new = answers[i]
                    else:
                        new["edited_by"] = rules.tag(role)
                        original = answers[i].get("original") or (None if "edited_by" in answers[i] else old)
                        if original and rules.is_done(original):
                            new["original"] = original
                answers[i] = new
            for i, text in body.remarks.items():
                remarks.setdefault(str(i), {})[rules.tag(role)] = rules.clean_text(text, 1000)
        except ValueError as e:
            raise HTTPException(422, str(e))
        for i, mark in body.marks.items():
            if mark == "ok" and not rules.is_done(answers[i]):
                raise HTTPException(422, f"Point {i + 1} is not finished, so it cannot be approved yet.")
            point = marks["points"].setdefault(str(i), {})
            point.pop(me, None)
            if mark:
                point[me] = mark
        if role == "Super Admin":
            marks["open"] = sorted({*marks["open"], *body.remarks, *body.marks})
        c.forms.update_one({"_id": row["_id"]}, {"$set": {column: answers, "remarks": remarks, "marks": marks}, "$inc": {"version": 1}})
        return form_view(c, get_row(c, district, period), user, seats(c))


def _numbers(topics):
    return ", ".join(str(i + 1) for i in sorted(topics))


class Action(BaseModel):
    version: int
    action: Literal["submit", "take", "accept", "return_aic", "return_zic", "approve", "reject", "reopen", "remove", "restore"]
    note: str = Field("", max_length=2000)


@app.post("/api/forms/{district}/action")
def move_form(district: str, period: str, body: Action, user=Depends(reader)):
    in_scope(user, district)
    role = user["role"]
    note = "" if role == "AIC" else rules.clean_text(body.note).strip()  # an AIC does not write remarks
    rule = rules.ACTIONS.get((role, body.action))
    if not rule:
        raise HTTPException(403, "Your role cannot do this.")
    allowed_from, stage, needs_note = rule
    with db.tx() as c:
        row = get_row(c, district, period)
        if row["version"] != body.version or row["stage"] not in allowed_from:
            raise HTTPException(409, "This form has changed. Reload to see the latest copy.")
        marks, me = rules.get_marks(row["marks"]), rules.tag(role)
        mine = {int(i): p[me] for i, p in marks["points"].items() if me in p}
        back = [i for i in sorted(mine) if mine[i] == "back"]
        returning = stage.startswith("returned")
        if needs_note and not note and not (returning and back):
            raise HTTPException(422, "Write a remark first.")
        draft, sent, remarks = row["draft"], row["sent"], row["remarks"]
        if row["stage"] in rules.HOLDS["AIC"]:
            sent = draft  # whoever moves it on, it goes on from what is filled in so far
        if body.action in ("submit", "accept", "approve"):
            missing = rules.missing_topics(sent)
            if missing:
                raise HTTPException(422, "Still to finish: " + "; ".join(missing)
                                    + ". Each needs a constituency, a score, a heading and a description.")
        if body.action in ("accept", "approve"):
            if back:
                raise HTTPException(422, f"You marked point {_numbers(back)} to be returned. Return the form, or approve the point first.")
            left = [i for i in range(len(rules.TOPICS)) if i not in mine]
            if left and role != "Super Admin":
                raise HTTPException(422, f"Open the form and approve or return each point first. Still to decide: {_numbers(left)}.")
        marks["fix"], marks["open"] = [], []
        if returning:
            silent = [i for i in back if not remarks.get(str(i), {}).get(me, "").strip()]
            if silent:
                raise HTTPException(422, f"Write a remark on point {_numbers(silent)}, so it is clear what to correct.")
            marks["fix"] = back
            # What comes back changed needs a new decision from everyone; approvals of the other points stay.
            marks["points"] = {i: p for i, p in marks["points"].items() if int(i) not in back} if back else {}
            if back:
                note = f"बिंदु {_numbers(back)}" + (f": {note}" if note else "")
        elif stage in ("removed", "draft"):
            marks["points"] = {}
        elif body.action == "reopen":  # the final decision is open again
            marks["points"] = {i: {w: m for w, m in p.items() if w == "ZIC"} for i, p in marks["points"].items()}
        if stage in ("returned_aic", "removed"):  # the AIC goes on from the copy that was reviewed
            draft = [{k: v for k, v in a.items() if k not in ("original", "edited_by")} for a in sent]
        if stage == "removed":  # the text stays in the working copy, so it can be restored
            sent = None
        c.forms.update_one({"_id": row["_id"]}, {"$set": {"stage": stage, "draft": draft, "sent": sent, "marks": marks}, "$inc": {"version": 1}})
        at = now()
        c.add("history", [{"district": district, "period": period, "user_id": user["id"], "role": rules.tag(role), "action": body.action, "note": note, "at": at}])
        notify(c, district, period, stage, body.action, user, note, at)
        if body.action == "approve":
            last = {r["action"]: r["user_id"] for r in c.history.find({"district": district, "period": period}).sort("_id")}
            c.approved_forms.insert_one({"district": district, "period": period, "answers": sent, "filled_by": last.get("submit") or last.get("take") or user["id"],
                                         "accepted_by": last.get("accept", ""), "approved_by": user["id"], "approved_at": at})
        if body.action == "reopen":  # keep the final copy before it can be changed
            final = c.approved_forms.find_one_and_delete({"district": district, "period": period}, {"_id": 0})
            if final:  # a rejected form has none
                c.add("reopened_forms", [{**final, "reopened_by": user["id"], "reopened_at": at}])
        view = form_view(c, get_row(c, district, period), user, seats(c))
    store.save(period, [district])  # after the database has saved
    return view


# ---------- notifications

@app.get("/api/notifications")
def notifications(user=Depends(reader)):
    with db.tx(read=True) as c:
        rows = list(c.notifications.find({"user_id": user["id"]}).sort("_id", -1).limit(100))
    return [{"id": r["_id"], **{k: r[k] for k in ("district", "period", "action", "by_id", "by_role", "note", "at", "seen")}}
            for r in rows if r["district"] in user["scope"]]


class Seen(BaseModel):
    ids: list[int] = Field(max_length=100)


@app.post("/api/notifications/seen")
def mark_seen(body: Seen, user=Depends(reader)):
    with db.tx() as c:
        c.notifications.update_many({"_id": {"$in": body.ids}, "user_id": user["id"]}, {"$set": {"seen": True}})
    return {"ok": True}


@app.get("/api/approved")
def approved(period: str, user=Depends(auth.needs("GM", "Super Admin"))):
    with db.tx(read=True) as c:
        rows = list(c.approved_forms.find({"period": period}, {"_id": 0}).sort("district"))
    return [{**r, "answers": None, "edits": sum("edited_by" in a or "original" in a for a in r["answers"])} for r in rows]


@app.get("/api/trend")
def trend(period: str, user=Depends(auth.needs("ZIC", "GM", "Super Admin"))):
    """Scores of the eight months (or old weeks) up to the chosen one, for the line chart."""
    with db.tx(read=True) as c:
        last = sorted(p for p in c.forms.distinct("period") if p <= period and len(p) == len(period))[-8:]
        rows = list(c.forms.find({"sent": {"$ne": None}, "stage": {"$ne": "rejected"}, "period": {"$in": last}}, {"district": 1, "period": 1, "sent": 1})
                    .sort([("period", 1), ("district", 1)]))
    months = {}
    for r in rows:
        if r["district"] in user["scope"]:
            months.setdefault(r["period"], []).append({"district": r["district"], "answers": r["sent"]})
    return [{"district": f["district"], "period": period, "scores": rules.scores(f["answers"])}
            for period, forms in months.items() for f in summary.by_district(forms)]


def reports(c, user, period):
    """The names of all of this person's forms of the month, and those that count as a report: sent, and not rejected.

    Always the sent copy, as on the dashboard.
    """
    holders, past = seats(c), moves(c, period)
    rows = [r for r in c.forms.find({"period": period}).sort("district") if r["district"] in user["scope"]]
    return [r["district"] for r in rows], [form_view(c, r, user, holders, False, past) for r in rows if r["sent"] and r["stage"] != "rejected"]


@app.get("/api/summary")
def summaries(period: str, user=Depends(auth.needs("ZIC", "GM", "Super Admin"))):
    """The written summary of all of this person's districts, each division (zone), each district and each form that was sent."""
    with db.tx(read=True) as c:
        names, forms = reports(c, user, period)
        every = [r["district"] for r in c.forms.find({"period": period}, {"district": 1})]
        ready = {(w["level"], w["name"]): w["text"] for w in written(c, period) if w["state"] == "approved"}

    def text(group, wanted):
        return {"stage": "approved" if len(group) == len(wanted) and all(f["stage"] == "approved" for f in group) else "gm",
                "text": summary.district(group, wanted), "average": summary.average(summary.by_district(group)), "forms": [f["district"] for f in group]}

    def words(level, name, group):
        """The approved summary, or the one from fixed rules. A ZIC with a part of the place gets one of their own part."""
        whole = all(n in user["scope"] for n in drafts.inside(level, name, every))
        return [ready[level, name]] if whole and (level, name) in ready else summary.many([f for f in forms if f["district"] in group], group)
    zones = {z: [n for n in names if rules.district_of(n) in ds] for z, ds in rules.ZONES.items()}
    one = {f["district"]: {**text([f], [f["district"]]), "short": summary.one(f["answers"], short=True)} for f in forms}
    whole = {d: text([f for f in forms if f["whole"] == d], [n for n in names if rules.district_of(n) == d]) for d in {f["whole"] for f in forms}}
    for d, entry in whole.items():
        if ("district", d) in ready and all(n in user["scope"] for n in drafts.inside("district", d, every)):
            entry["text"] = [ready["district", d]]
            entry["checked"] = True
            if d in one:
                one[d]["short"] = entry["text"]
    return {"all": words("state", "", names),
            "zones": {z: words("division", z, ns) for z, ns in zones.items() if ns},
            "districts": {name: {**one.get(name, {}), **whole.get(name, {})} for name in {**one, **whole}},
            "acs": sorted(n for f in forms for n in f["acs"])}


def written(c, period):
    """Every written summary of a month: where it stands, what it is written from and its text."""
    rows = {(r["level"], r["name"]): r for r in c.summaries.find({"period": period})}
    month = list(c.forms.find({"period": period}).sort("district"))
    names = [r["district"] for r in month]
    forms = [{"district": r["district"], "whole": rules.district_of(r["district"]), "stage": r["stage"], "answers": r["sent"]}
             for r in month if r["sent"] and r["stage"] != "rejected"]
    out, approved = [], {}
    places = [("district", d) for d in dict.fromkeys(map(rules.district_of, names))] \
        + [("division", z) for z in rules.ZONES if drafts.inside("division", z, names)] + [("state", "")] * bool(names)
    for level, name in places:
        row, from_ = rows.get((level, name)), drafts.sources(level, name, forms, names, approved)
        source = drafts.fingerprint(from_) if from_ else ""
        same = bool(row and source and row["source"] == source)
        state = "waiting" if not from_ else row["state"] if same else "changed" if row and row["text"] else "empty"
        if state == "approved" and level == "district":
            approved[name] = row["text"]
        out.append({"level": level, "name": name, "state": state, "source": source, "sources": from_, "tries": row["tries"] if same else 0,
                    "draft": row["draft"] if same else [], "problems": row["problems"] if same else [],
                    "model": row["model"] if same else "", "text": row["text"] if row else "",
                    "approved_by": row["approved_by"] if row else "", "at": row["at"] if row else "", "forms": drafts.inside(level, name, names)})
    return out


def worker_key():
    return os.environ.get("ALPHANODE_WORKER_KEY", "")


def mine(user, w):
    """A ZIC works on the summary of a district when all of its forms are theirs. The others are for the GM."""
    return user["role"] != "ZIC" or w["level"] == "district" and all(n in user["scope"] for n in w["forms"])


@app.get("/api/summaries")
def list_summaries(period: str, user=Depends(auth.needs("ZIC", "GM", "Super Admin"))):
    with db.tx(read=True) as c:
        return {"drafting": bool(worker_key()), "items": [{**w, "limit": drafts.LIMIT[w["level"]]} for w in written(c, period) if mine(user, w)]}


class SummaryStep(BaseModel):
    level: Literal["district", "division", "state"]
    name: str
    source: str  # what the person saw: refused if a report has changed since
    action: Literal["approve", "draft"]
    text: str = ""
    sure: bool = False


def find_summary(c, period, level, name, source):
    w = next((w for w in written(c, period) if (w["level"], w["name"]) == (level, name)), None)
    if not w or not w["sources"]:
        raise HTTPException(404, "This summary cannot be written yet.")
    if w["source"] != source:
        raise HTTPException(409, "A report has changed since you opened this page. Reload it.")
    return w


def keep_summary(c, period, w, **new):
    row = {k: w[k] for k in ("level", "name", "source", "draft", "problems", "model", "tries", "text", "approved_by", "at")}
    c.summaries.replace_one({"level": w["level"], "name": w["name"], "period": period}, {**row, "period": period, **new}, upsert=True)


@app.post("/api/summaries")
def step_summary(period: str, body: SummaryStep, user=Depends(auth.needs("ZIC", "GM", "Super Admin"))):
    with db.tx() as c:
        w = find_summary(c, period, body.level, body.name, body.source)
        if not mine(user, w):
            raise HTTPException(404, "This summary cannot be written yet.")
        if body.action == "draft":
            if not worker_key():
                raise HTTPException(422, "Drafting is not turned on.")
            keep_summary(c, period, w, state="wanted", tries=0, draft=[], problems=[])
            return {"ok": True}
        text = " ".join(rules.clean_text(body.text).split())
        if not text or len(text) > drafts.LIMIT[body.level]:
            raise HTTPException(422, f"Write a summary of up to {drafts.LIMIT[body.level]} letters.")
        odd = drafts.check_text(body.level, body.name, w["sources"], text)
        if odd and not body.sure:
            return {"ok": False, "check": odd}
        keep_summary(c, period, w, state="approved", text=text, approved_by=user["id"], at=now())
        activity.add(c, user["id"], "summary_approved", f"{body.level} {body.name}".strip() + f", {period}")
    return {"ok": True}


# ---------- the computer with the model

def worker(request: Request):
    if not worker_key():
        raise HTTPException(404, "Not found.")
    if not hmac.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {worker_key()}".encode()):
        raise HTTPException(401, "Wrong key.")


@app.post("/api/drafts/next", dependencies=[Depends(worker)])
def next_draft():
    """The next summary to draft, or nothing. Districts of this month come by themselves; anything else when a person asks."""
    this = rules.current_period()
    with db.tx(read=True) as c:
        asked = sorted(c.summaries.distinct("period", {"state": "wanted"}), reverse=True)
        for period in dict.fromkeys([this, *asked]):
            for w in written(c, period):
                if w["state"] == "wanted" or period == this and w["level"] == "district" and w["state"] in ("empty", "changed"):
                    return {"level": w["level"], "name": w["name"], "period": period, "source": w["source"], "schema": drafts.SCHEMA,
                            "messages": drafts.messages(w["level"], w["name"], w["sources"], w["problems"])}
    return None


class Draft(BaseModel):
    level: Literal["district", "division", "state"]
    name: str
    period: str
    source: str
    model: str = Field(max_length=100)
    draft: Any = None


@app.post("/api/drafts/done", dependencies=[Depends(worker)])
def draft_done(body: Draft):
    body.draft = drafts.tidy(body.draft)
    with db.tx() as c:
        w = find_summary(c, body.period, body.level, body.name, body.source)
        if w["state"] == "approved":  # a person was faster
            return {"problems": []}
        problems = drafts.check(body.level, body.name, w["sources"], body.draft)
        tries = w["tries"] + 1
        usable = isinstance(body.draft, dict) and "जवाब तय रूप में नहीं है।" not in problems
        keep_summary(c, body.period, w, state="wanted" if problems and tries < drafts.TRIES else "draft", tries=tries, model=body.model,
                     draft=body.draft["sentences"] if usable else [], problems=problems)
    return {"problems": problems}


@app.get("/api/report")
def report(period: str, format: Literal["xlsx", "docx"], level: Literal["ac", "district", "division", "state"], name: str = "",
           user=Depends(auth.needs("GM", "Super Admin"))):
    """A report of one constituency, district, division (zone) or the whole state, with its written summary."""
    ac = next((a for a in rules.GEO["constituencies"] if level == "ac" and str(a["no"]) == name), None)
    districts = {"ac": rules.DISTRICTS if ac else [], "district": [name] if name in rules.DISTRICTS else [],
                 "division": rules.ZONES.get(name, []), "state": rules.DISTRICTS}[level]
    with db.tx(read=True) as c:
        names, forms = reports(c, user, period)
        checked = next((w["text"] for w in written(c, period) if (w["level"], w["name"], w["state"]) == (level, name, "approved")), None)
    names = [n for n in names if rules.district_of(n) in districts]
    forms = [f for f in forms if f["district"] in names and (not ac or ac["no"] in f["acs"])]
    if ac:
        names = [f["district"] for f in forms]
    if not forms:
        raise HTTPException(404, "There is no report to download yet.")
    title = {"ac": lambda: f"{ac['hindi']} ({ac['no']}) विधानसभा", "district": lambda: f"{rules.hindi(name)} ज़िला",
             "division": lambda: f"{rules.hindi(name)} संभाग", "state": lambda: "पूरा राज्य"}[level]()
    record_download(user, f"{level} report {name}".strip(), period, format)
    extra = export.make_report(forms, names, title, whole=level in ("division", "state"), ac=ac and ac["no"], checked=checked)
    data = (export.to_excel if format == "xlsx" else export.to_word)(forms, period, extra)
    return file_response(data, format, f"{level}-{name.replace(' ', '-')}" if name else level, period)


@app.get("/api/submissions")
def submissions(user=Depends(reader)):
    """Every form of this person's districts that was ever submitted, newest first. Without the answers."""
    with db.tx(read=True) as c:
        past = {}
        for h in c.history.find({}, {**MOVE, "district": 1, "period": 1}).sort("_id"):
            if h["district"] in user["scope"]:
                past.setdefault((h["district"], h["period"]), []).append(h)
        sent = {"$ne": [{"$ifNull": ["$sent", None]}, None]}  # only whether there is one
        rows = list(c.forms.find({}, {"_id": 0, "district": 1, "period": 1, "stage": 1, "sent": sent}))
    out = [{**r, "history": past[r["district"], r["period"]]} for r in rows
           if rules.last_submit(past.get((r["district"], r["period"]), []))]
    return sorted(out, key=lambda f: rules.last_submit(f["history"])["at"], reverse=True)


@app.get("/api/export")
def download(period: str, format: Literal["xlsx", "docx"], district: list[str] = Query(), user=Depends(reader)):
    wanted = set(district)
    with db.tx(read=True) as c:
        holders, past = seats(c), moves(c, period)
        rows = c.forms.find({"period": period}).sort("district")
        forms = [form_view(c, r, user, holders, past=past) for r in rows if r["district"] in wanted and r["district"] in user["scope"]]
    forms = [f for f in forms if f["answers"]]
    if not forms:
        raise HTTPException(404, "There is no form to download yet.")
    record_download(user, ", ".join(f["district"] for f in forms) if len(forms) <= 10 else f"{len(forms)} forms", period, format)
    data = (export.to_excel if format == "xlsx" else export.to_word)(forms, period)
    return file_response(data, format, forms[0]["district"].replace(" ", "-") if len(forms) == 1 else "districts", period)


def record_download(user, what, period, format):
    with db.tx() as c:
        activity.add(c, user["id"], "download", f"{what}, {period}, {'Word' if format == 'docx' else 'Excel'}")


def file_response(data, format, name, period):
    kind = "spreadsheetml.sheet" if format == "xlsx" else "wordprocessingml.document"
    return Response(data, media_type=f"application/vnd.openxmlformats-officedocument.{kind}",
                    headers={"Content-Disposition": f'attachment; filename="AlphaNode-{name}-{period}.{format}"'})


# ---------- people and access

class NewUser(BaseModel):
    id: str
    role: Literal["AIC", "ZIC", "GM", "Super Admin"]
    districts: list[str] = []
    password: str = Field("", max_length=200)  # empty: make one
    email: str = Field("", max_length=120)  # the company Google account, for Google sign-in


class EditUser(BaseModel):
    active: bool | None = None
    email: str | None = Field(None, max_length=120)  # "" removes it
    districts: list[str] | None = None
    was: list[str] | None = None  # the districts the page showed, so that two changes do not undo each other


def user_list(c):
    held = {}
    for r in c.seats.find().sort("district"):
        held.setdefault(r["user_id"], []).append(r["district"])
    return [{"id": u["_id"], "role": u["role"], "active": u["active"], "email": u.get("email", ""), "districts": held.get(u["_id"], [])}
            for u in c.users.find().sort([("role", 1), ("_id", 1)])]


def assign(c, user_id, role, districts):
    if districts and role not in ("AIC", "ZIC"):
        raise HTTPException(422, "Only an AIC or a ZIC has assigned districts.")
    if set(districts) - set(areas.names(c)):
        raise HTTPException(422, "Unknown district.")
    # A district held by someone else moves to this person.
    c.seats.delete_many({"$or": [{"user_id": user_id}, {"role": role, "district": {"$in": districts}}]})
    if districts:
        c.seats.insert_many([{"role": role, "district": d, "user_id": user_id} for d in set(districts)])


def set_email(c, user_id, email):
    """Checks the email and that no one else has it. Returns it in small letters, or "" for none."""
    try:
        email = auth.clean_email(email, google_login.domain())
    except ValueError as e:
        raise HTTPException(422, str(e))
    other = email and c.users.find_one({"email": email, "_id": {"$ne": user_id}})
    if other:
        raise HTTPException(409, f"{email} is already on {other['_id']}.")
    return email


def find_user(c, user_id):
    u = c.users.find_one({"_id": user_id})
    if not u:
        raise HTTPException(404, "Person not found.")
    return u


@app.get("/api/users")
def users(_=Depends(admin)):
    with db.tx(read=True) as c:
        return user_list(c)


@app.post("/api/users")
def add_user(body: NewUser, me=Depends(admin)):
    user_id = body.id.strip().upper()
    if not re.fullmatch(r"[A-Z0-9-]{3,20}", user_id):
        raise HTTPException(422, "Use 3 to 20 letters, numbers or dashes for the ID.")
    if body.password and len(body.password) < 10:
        raise HTTPException(422, "Use at least 10 characters.")
    password = body.password or auth.temporary_password()
    with db.tx() as c:
        if c.users.find_one({"_id": user_id}):
            raise HTTPException(409, f"{user_id} already exists.")
        email = set_email(c, user_id, body.email)
        c.users.insert_one(auth.new_user(user_id, body.role, auth.hash_password(password), must_change=True, email=email))
        assign(c, user_id, body.role, body.districts)
        activity.add(c, me["id"], "user_added", f"{user_id}, {body.role}" + "".join(f", {d}" for d in sorted(body.districts)) + (f", {email}" if email else ""))
        return {"id": user_id, "password": password, "users": user_list(c)}


@app.patch("/api/users/{user_id}")
def edit_user(user_id: str, body: EditUser, me=Depends(admin)):
    with db.tx() as c:
        u = find_user(c, user_id)
        if body.active is not None:
            if user_id == me["id"]:
                raise HTTPException(422, "You cannot turn off your own account.")
            c.users.update_one({"_id": user_id}, {"$set": {"active": body.active}})
            if not body.active:
                c.sessions.delete_many({"user_id": user_id})
            activity.add(c, me["id"], "user_on" if body.active else "user_off", user_id)
        if body.email is not None and body.email.strip().lower() != u.get("email", ""):
            email = set_email(c, user_id, body.email)
            c.users.update_one({"_id": user_id}, {"$set": {"email": email}} if email else {"$unset": {"email": ""}})
            if u.get("email"):  # the old Google account no longer gets in
                c.sessions.delete_many({"user_id": user_id, "method": "google"})
            activity.add(c, me["id"], "user_email", f"{user_id}: {email or 'none'}")
        if body.districts is not None:
            has = sorted(r["district"] for r in c.seats.find({"user_id": user_id}))
            if body.was is not None and has != sorted(body.was):
                raise HTTPException(409, "The districts of this person changed meanwhile. Reload to see the latest list.")
            assign(c, user_id, u["role"], body.districts)
            activity.add(c, me["id"], "user_districts", f"{user_id}: {', '.join(sorted(body.districts)) or 'none'}")
        return user_list(c)


@app.post("/api/users/{user_id}/reset-password")
def reset_password(user_id: str, me=Depends(admin)):
    password = auth.temporary_password()
    with db.tx() as c:
        find_user(c, user_id)
        c.users.update_one({"_id": user_id}, {"$set": {"password": auth.hash_password(password), "must_change": True, "failures": 0, "locked_until": 0}})
        c.sessions.delete_many({"user_id": user_id})
        activity.add(c, me["id"], "password_reset", user_id)
    return {"id": user_id, "password": password}


@app.get("/api/activity")
def activity_page(before: int = 0, _=Depends(admin)):
    """The activity record, newest first. backup: when backup.py last made one, if ever."""
    with db.tx(read=True) as c:
        return {"rows": activity.page(c, before), "size": activity.PAGE, "backup": activity.last_backup(c)}


# ---------- the mapping: which constituencies, AIC and ZIC each form has

def mapping(c):
    held = seats(c)
    out = {d: [] for d in rules.DISTRICTS}
    for r in sorted(c.areas.find(), key=lambda r: (len(r["_id"]), r["_id"])):
        out[r["district"]].append({"name": r["_id"], "acs": r["acs"], "AIC": held[r["_id"]].get("AIC", ""), "ZIC": held[r["_id"]].get("ZIC", "")})
    return out


class Area(BaseModel):
    name: str = ""  # the form it was before; empty for a new one
    acs: list[int]
    AIC: str = ""
    ZIC: str = ""


class Mapping(BaseModel):
    was: list[Area]  # what the page showed, so that two people do not overwrite each other
    forms: list[Area] = Field(max_length=20)


@app.get("/api/mapping")
def get_mapping(_=Depends(admin)):
    with db.tx(read=True) as c:
        return mapping(c)


@app.put("/api/mapping/{district}")
def set_mapping(district: str, body: Mapping, user=Depends(admin)):
    if district not in rules.DISTRICTS:
        raise HTTPException(404, "Unknown district.")
    with db.tx() as c:
        if mapping(c)[district] != [f.model_dump() for f in body.was]:
            raise HTTPException(409, "Someone else changed this district. Reload to see the latest mapping.")
        roles = {u["_id"]: u["role"] for u in c.users.find()}
        if any(who and roles.get(who) != role for f in body.forms for role, who in (("AIC", f.AIC), ("ZIC", f.ZIC))):
            raise HTTPException(422, "Choose an AIC and a ZIC from the list.")
        try:
            areas.change(c, district, [f.model_dump() for f in body.forms])
        except ValueError as e:
            raise HTTPException(422, str(e))
        activity.add(c, user["id"], "mapping", district)
        return mapping(c)


# ---------- the built React app

@app.get("/{path:path}")
def web(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "Not found.")
    if not (DIST / "index.html").exists():
        return JSONResponse({"detail": "Build the frontend first: npm run build"}, 503)
    file = (DIST / path).resolve()
    if file.is_file() and file.is_relative_to(DIST) and file.name != "index.html":
        return FileResponse(file)
    if TEST:
        page = (DIST / "index.html").read_text(encoding="utf-8")
        return HTMLResponse(page.replace("<html ", '<html class="test" ', 1))
    return FileResponse(DIST / "index.html")
