"""Sign-in with a company Google account.

The sign-in page shows Google's own button (Google Identity Services). Google hands the page a signed ID token, the page
sends it to /api/sign-in/google, and check() here makes sure that:

  - Google signed it, with one of the keys Google publishes (RS256),
  - it was made for this app's client ID and by Google (aud, iss), and has not expired (exp),
  - the email is verified, and the account belongs to the company's Google Workspace (hd) with an email of that domain.

Google is asked only at sign-in. After that the app's own session follows, 6 hours at most (auth.SESSION_SECONDS), and a
person turned off on the Users page is refused on their very next request.

Settings (on Render: the Environment page):
  GOOGLE_CLIENT_ID   the OAuth web client ID from Google Cloud. Without it the Google button is not shown.
  GOOGLE_DOMAIN      the Google Workspace domain. alphanc.in unless set.
"""
import base64
import json
import os
import re
import threading
import time
import urllib.request

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

CERTS = "https://www.googleapis.com/oauth2/v3/certs"
ISSUERS = ("accounts.google.com", "https://accounts.google.com")
SKEW = 60  # seconds that the server clock may be off


def client_id():
    return os.environ.get("GOOGLE_CLIENT_ID", "").strip()


def domain():
    return (os.environ.get("GOOGLE_DOMAIN") or "alphanc.in").strip().lower()


class Refused(Exception):
    """The token is not good enough. `reason` is for the log; `wrong_domain` asks the person to use the company account."""
    def __init__(self, reason, wrong_domain=False):
        super().__init__(reason)
        self.reason, self.wrong_domain = reason, wrong_domain


def _b64(part):
    return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))


def _number(part):
    return int.from_bytes(_b64(part), "big")


class _Keys:
    """Google's public keys, kept as long as Google says (Cache-Control max-age). An unknown key ID fetches them again,
    at most once a minute, because Google changes its keys every few days."""

    def __init__(self, fetch=None):
        self._fetch = fetch or self._download
        self._keys, self._until, self._last = {}, 0, 0
        self._lock = threading.Lock()

    @staticmethod
    def _download():
        with urllib.request.urlopen(CERTS, timeout=10) as r:
            age = re.search(r"max-age=(\d+)", r.headers.get("Cache-Control", ""))
            return json.load(r), int(age.group(1)) if age else 3600

    def get(self, kid):
        with self._lock:
            now = time.time()
            if now > self._until or (kid not in self._keys and now - self._last > 60):
                self._last = now
                data, age = self._fetch()
                self._keys = {k["kid"]: rsa.RSAPublicNumbers(_number(k["e"]), _number(k["n"])).public_key()
                              for k in data.get("keys", []) if k.get("kty") == "RSA" and k.get("kid")}
                self._until = now + age
            return self._keys.get(kid)


KEYS = _Keys()


def check(token, now=None):
    """Returns the verified email in small letters. Raises Refused."""
    wanted = client_id()
    if not wanted:
        raise Refused("GOOGLE_CLIENT_ID is not set")
    try:
        head, body, sig = token.split(".")
        header, claims = json.loads(_b64(head)), json.loads(_b64(body))
        signature = _b64(sig)
    except ValueError:
        raise Refused("not a token")
    if not isinstance(header, dict) or not isinstance(claims, dict) or header.get("alg") != "RS256":
        raise Refused("not an RS256 token")
    try:
        key = KEYS.get(header.get("kid"))
    except (OSError, ValueError, KeyError):
        raise Refused("Google's keys could not be fetched")
    if not key:
        raise Refused("unknown key")
    try:
        key.verify(signature, f"{head}.{body}".encode(), padding.PKCS1v15(), hashes.SHA256())
    except InvalidSignature:
        raise Refused("bad signature")

    now = time.time() if now is None else now
    if claims.get("iss") not in ISSUERS:
        raise Refused("not made by Google")
    if claims.get("aud") != wanted:
        raise Refused("made for another app")
    if not isinstance(claims.get("exp"), (int, float)) or now > claims["exp"] + SKEW:
        raise Refused("expired")
    if isinstance(claims.get("iat"), (int, float)) and claims["iat"] > now + SKEW:
        raise Refused("made in the future")
    email = str(claims.get("email", "")).strip().lower()
    if claims.get("email_verified") not in (True, "true"):
        raise Refused("email not verified")
    if str(claims.get("hd", "")).lower() != domain() or not email.endswith("@" + domain()):
        raise Refused(f"not a {domain()} Workspace account", wrong_domain=True)
    return email
