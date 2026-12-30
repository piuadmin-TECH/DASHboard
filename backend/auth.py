"""Passwords, sessions and the signed-in user."""
import hashlib
import hmac
import logging
import math
import os
import re
import secrets
import time

from fastapi import Depends, HTTPException, Request

import activity
import areas
import db
import rules

COOKIE = "alphanode_session"
LOG = logging.getLogger("uvicorn.error")
SESSION_SECONDS = 6 * 3600  # a session ends 6 hours after sign-in, however it was made
MAX_FAILURES, LOCK_SECONDS = 5, 15 * 60


def hash_password(password):
    salt = os.urandom(16)
    return salt.hex() + ":" + hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1).hex()


def check_password(password, stored):
    salt, digest = stored.split(":")
    got = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(got.hex(), digest)


_DUMMY = hash_password("not a real password")


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def new_user(user_id, role, password, must_change=False, email=""):
    """email: the person's company Google account, for Google sign-in. Left out when there is none."""
    row = {"_id": user_id, "role": role, "password": password, "active": True, "must_change": must_change, "failures": 0, "locked_until": 0}
    return {**row, "email": email} if email else row


def temporary_password():
    return secrets.token_urlsafe(10)


class Locked(Exception):
    """The account is closed for some minutes after too many wrong passwords."""
    def __init__(self, minutes):
        self.minutes = minutes


def _id_key(user_id):
    """DH-01, dh 1 and DH1 are the same login to a person: compare the letters and the number only."""
    m = re.fullmatch(r"([A-Z]+)0*(\d+)", re.sub(r"[\W_]", "", user_id.upper()))
    return m.groups() if m else user_id.strip().upper()


def _find(c, user_id):
    exact = c.users.find_one({"_id": user_id.strip().upper()})
    if exact:
        return exact
    same = [r["_id"] for r in c.users.find({}, {"_id": 1}) if _id_key(r["_id"]) == _id_key(user_id)]
    return c.users.find_one({"_id": same[0]}) if len(same) == 1 else None


def _spellings(password):
    """The password as typed, without spaces around it, and in the xxxx-xxxx-xxxx form of the online logins.

    Those have small letters and the digits 2 to 7 only, so capitals, spaces, other dashes, 0 and 1 are slips.
    """
    plain = re.sub(r"[\W_]", "", password).lower().replace("0", "o").replace("1", "l")
    online = ["-".join((plain[:4], plain[4:8], plain[8:]))] if re.fullmatch(r"[a-z2-7]{12}", plain) else []
    return dict.fromkeys([password, password.strip(), *online])


def sign_in(user_id, password):
    """Returns a session token, or None. The caller must not say which part was wrong. Raises Locked."""
    with db.tx() as c:
        u = _find(c, user_id)
        ok = any(check_password(p, u["password"] if u else _DUMMY) for p in _spellings(password))
        if not u:
            LOG.info("Sign-in refused: no such username")  # not the text itself, it could be a password
            return None
        now = time.time()
        if u["locked_until"] > now:
            LOG.info("Sign-in refused: %s is locked", u["_id"])
            raise Locked(math.ceil((u["locked_until"] - now) / 60))
        if not ok:
            failures = u["failures"] + 1
            locked = now + LOCK_SECONDS if failures >= MAX_FAILURES else 0
            c.users.update_one({"_id": u["_id"]}, {"$set": {"failures": 0 if locked else failures, "locked_until": locked}})
            activity.add(c, u["_id"], "locked" if locked else "wrong_password")
            LOG.info("Sign-in refused: wrong password for %s, try %s of %s", u["_id"], failures, MAX_FAILURES)
            return None
        if not u["active"]:
            activity.add(c, u["_id"], "refused_off")
            return None
        c.users.update_one({"_id": u["_id"]}, {"$set": {"failures": 0, "locked_until": 0}})
        return _start(c, u["_id"], "password")


def _start(c, user_id, method):
    now = time.time()
    c.sessions.delete_many({"expires": {"$lt": now}})
    token = secrets.token_urlsafe(32)
    c.sessions.insert_one({"_id": token_hash(token), "user_id": user_id, "expires": now + SESSION_SECONDS, "method": method})
    activity.add(c, user_id, "sign_in" if method == "password" else "sign_in_google")
    return token


class NotListed(Exception):
    """A good company Google account whose email is on no one's account on the Users page."""


class TurnedOff(Exception):
    """The account of this email is turned off on the Users page."""


def google_sign_in(email):
    """Returns a session token for the person whose account has this verified company email. Raises NotListed or TurnedOff.
    Google already checked the person, so the password, its lock and a temporary password do not matter here."""
    with db.tx() as c:  # a refusal is recorded too, so it must not raise inside, which would undo the record
        u = c.users.find_one({"email": email})
        if not u:
            activity.add(c, email, "google_unknown")
            refused = NotListed
        elif not u["active"]:
            activity.add(c, u["_id"], "refused_off", "Google")
            refused = TurnedOff
        else:
            return _start(c, u["_id"], "google")
    LOG.info("Google sign-in refused: %s", refused.__name__)
    raise refused()


EMAIL = re.compile(r"[a-z0-9._%+-]+@[a-z0-9.-]+\.[a-z]{2,}")


def clean_email(email, domain):
    """An email for the Users page in small letters, or "" to remove it. Raises ValueError with the reason."""
    email = (email or "").strip().lower()
    if email and not EMAIL.fullmatch(email):
        raise ValueError("This is not an email address.")
    if email and not email.endswith("@" + domain):
        raise ValueError(f"Use the person's @{domain} email.")
    return email


class Scope:
    """The forms a person may open. A form of an earlier mapping belongs to everyone who has a part of its district now."""

    def __init__(self, held, now):
        self.held, self.now = set(held), now
        self.districts = {rules.district_of(name) for name in held}

    def __contains__(self, name):
        return name in self.held or name not in self.now and rules.district_of(name) in self.districts


def signed_in(request: Request):
    """The user behind the cookie. Role and districts are read fresh on every request."""
    token = request.cookies.get(COOKIE, "")
    with db.tx(read=True) as c:
        session = c.sessions.find_one({"_id": token_hash(token), "expires": {"$gt": time.time()}})
        u = session and c.users.find_one({"_id": session["user_id"], "active": True})  # turned off: refused at once
        if not u:
            raise HTTPException(401, "Please sign in.")
        if u["role"] in ("GM", "Super Admin"):
            districts = areas.names(c)
        else:
            districts = [r["district"] for r in c.seats.find({"user_id": u["_id"], "role": u["role"]}).sort("district")]
        now = set(areas.names(c))
    # Someone who signed in with Google does not use the temporary password, so it does not hold them up.
    must_change = u["must_change"] and session.get("method") != "google"
    return {"id": u["_id"], "role": u["role"], "districts": districts, "scope": Scope(districts, now), "must_change": must_change}


def needs(*roles):
    def check(user=Depends(signed_in)):
        if user["must_change"]:
            raise HTTPException(403, "Change your temporary password first.")
        if user["role"] not in roles:
            raise HTTPException(403, "Your role cannot do this.")
        return user
    return check
