"""Storage: everything is kept in MongoDB.

MONGODB_URL is the address, as MongoDB Atlas shows it. On your computer it comes from the file .alphanode.env in your user
folder (dev.py makes it), outside the project so that it is never uploaded with the code. On Render it is on the Environment page. Without it, the app uses a MongoDB on this computer. The database is
called alphanode, unless the address names another one. The server has to be a replica set, because only those can save
several changes together. Atlas always is one; a MongoDB on this computer is made into one at the first start.

The collections, and what _id is in each:

  users           the login, such as AIC-007. Also role, password, active, must_change, failures, locked_until, and
                  email (the company Google account for Google sign-in; missing when there is none, never on two people)
  sessions        a fingerprint of the cookie. user_id, expires, method (password or google)
  areas           the name of a form, such as "Kota 1". district, acs (its constituencies). The forms of each month
  seats           role, district (the name of a form), user_id. One AIC and one ZIC for each form; a person may hold several
  forms           one for each district (the name of a form) and period:
                    draft    the AIC's working copy
                    sent     the copy the ZIC and GM read, or null
                    acs      the constituencies this form was made for
                    marks    {"points": {"3": {"ZIC": "ok" or "back"}}, "fix": [the returned topics; empty means all]}
                    remarks  {"3": {"ZIC": "text"}}
                    stage, version
  history         a number. Every move of a form: district, period, user_id, role, action, note, at
  approved_forms  the approved database: final copies, written once and never edited
  reopened_forms  a number. When the Super Admin reopens an approved form, its final copy is kept here
  notifications   a number. user_id, district, period, action, by_id, by_role, note, at, seen
  summaries       the written summary of each level, name and period. It is shown only once a person approved it, and only
                  while the reports it was written from are the same: source is a fingerprint of them.
                  state: wanted, draft or approved
  activity        a number. Sign-ins, downloads and changes to people and the mapping. Only added to, never edited
  counters        the last number given in each of these, and the lock that writers hold
"""
import os
import time
from contextlib import contextmanager
from functools import partial
from pathlib import Path

from bson.codec_options import CodecOptions
from bson.raw_bson import RawBSONDocument
from dotenv import load_dotenv
from pymongo import MongoClient
from pymongo.errors import PyMongoError
from pymongo.read_concern import ReadConcern
from pymongo.uri_parser import parse_uri
from pymongo.write_concern import WriteConcern

import areas
import rules

load_dotenv(Path.home() / ".alphanode.env")  # a setting that is there already wins

UNIQUE = {"seats": ("role", "district"), "forms": ("district", "period"), "approved_forms": ("district", "period"),
          "summaries": ("level", "name", "period")}
WAIT = 30  # seconds that a writer waits for its turn


def url():
    return os.environ.get("MONGODB_URL") or "mongodb://127.0.0.1:27017"


def online():
    """Render sets RENDER. Its servers have no permanent disk."""
    return bool(os.environ.get("RENDER"))


_clients = {}


def client():
    if url() not in _clients:
        _clients[url()] = MongoClient(url(), serverSelectionTimeoutMS=10_000, appname="AlphaNode")
    return _clients[url()]


def database(name=None):
    if name:
        return client()[name]
    base = client().get_default_database("alphanode")
    # The address for trying things out, pasted into Render by mistake: the live site never uses that database.
    return client()["alphanode"] if online() and base.name == "alphanode_dev" else base


def close():
    while _clients:
        _clients.popitem()[1].close()


def make_replica_set(address):
    """A new MongoDB on this computer becomes a replica set of one. Does nothing when it is one already.
    It waits a minute, because Windows starts the app and MongoDB at the same time."""
    host, port = parse_uri(address)["nodelist"][0]
    if host not in ("127.0.0.1", "localhost"):
        return
    with MongoClient(address, directConnection=True, serverSelectionTimeoutMS=60_000) as con:
        hello = con.admin.command("hello")
        if hello.get("isreplicaset"):  # started as one, but not set up yet
            con.admin.command("replSetInitiate", {"_id": "rs0", "members": [{"_id": 0, "host": f"{host}:{port}"}]})
        elif not hello.get("setName"):
            raise SystemExit("MongoDB has to run as a replica set. Start it with --replSet rs0, or see README.md.")
        for _ in range(300):
            if con.admin.command("hello")["isWritablePrimary"]:
                return
            time.sleep(.1)
        raise SystemExit("MongoDB did not become ready. Its log says why.")


def init():
    if not url().startswith("mongodb+srv:"):
        make_replica_set(url())
    d = database()
    for name, fields in UNIQUE.items():
        d[name].create_index([(f, 1) for f in fields], unique=True)
    d.sessions.create_index("user_id")
    try:  # an email is on one account only. The Users page checks it too, so a refused index does not stop the start
        d.users.create_index("email", unique=True, partialFilterExpression={"email": {"$gt": ""}})
    except PyMongoError as e:
        print("The index of users.email could not be made:", e)
    d.forms.create_index("period")
    d.history.create_index([("period", 1), ("district", 1), ("_id", 1)])
    d.notifications.create_index([("user_id", 1), ("_id", -1)])
    d.counters.update_one({"_id": "writer"}, {"$setOnInsert": {"n": 0}}, upsert=True)
    with tx() as c:
        add_new_topics(c)
        areas.start(c)


def add_new_topics(c):
    """Forms saved with 18 topics get the new 18 and 19, empty, and their old 18 becomes 20. Does nothing the next time."""
    def move(topic):
        return 19 if int(topic) == 17 else int(topic)

    for r in c.forms.find({"draft": {"$size": 18}}):
        marks = rules.get_marks(r["marks"])
        fix = [move(i) for i in marks["fix"]]
        c.forms.update_one({"_id": r["_id"]}, {"$set": {
            "draft": rules.with_new_topics(r["draft"]), "sent": rules.with_new_topics(r["sent"]),
            "remarks": {str(move(i)): v for i, v in r["remarks"].items()},
            "marks": {**marks, "points": {str(move(i)): v for i, v in marks["points"].items()}, "open": [move(i) for i in marks["open"]],
                      # the new topics are empty, so they must not be locked while a returned form is corrected
                      "fix": sorted({*fix, 17, 18}) if fix else []}}, "$inc": {"version": 1}})
    for collection in (c.approved_forms, c.reopened_forms):
        for r in collection.find({"answers": {"$size": 18}}):
            collection.update_one({"_id": r["_id"]}, {"$set": {"answers": rules.with_new_topics(r["answers"])}})


class _Collection:
    def __init__(self, collection, session):
        self.collection, self.session = collection, session

    def __getattr__(self, method):
        return partial(getattr(self.collection, method), session=self.session)


class _Transaction:
    """c.forms.find(...) is PyMongo's own find, as a part of this transaction."""

    def __init__(self, base, session):
        self._base, self._session = base, session

    def __getattr__(self, name):
        return _Collection(self._base[name], self._session)

    def raw(self, name):
        """A collection as MongoDB itself keeps it, for a backup."""
        return _Collection(self._base[name].with_options(CodecOptions(document_class=RawBSONDocument)), self._session)

    def add(self, name, rows):
        """Inserts rows that get the next numbers of their collection as _id, so that later ones always have a higher one."""
        if rows:
            last = self.counters.find_one_and_update({"_id": name}, {"$inc": {"n": len(rows)}}, upsert=True)
            first = (last["n"] if last else 0) + 1
            getattr(self, name).insert_many([{"_id": n, **row} for n, row in enumerate(rows, first)])


def _take_turn(session, base):
    """Starts the transaction once nobody else is writing. All writers change the same document first, and MongoDB refuses
    the second one until the first is done. So everything read after this is the latest, and stays so until the end."""
    end = time.monotonic() + WAIT
    while True:
        session.start_transaction(read_concern=ReadConcern("snapshot"), write_concern=WriteConcern("majority"))
        try:
            base.counters.update_one({"_id": "writer"}, {"$inc": {"n": 1}}, session=session)
            return
        except PyMongoError as e:
            session.abort_transaction()
            if not e.has_error_label("TransientTransactionError") or time.monotonic() > end:
                raise
            time.sleep(.01)


def _commit(session):
    for left in (2, 1, 0):
        try:
            return session.commit_transaction()
        except PyMongoError as e:  # the answer got lost: asking again never saves twice
            if not left or not e.has_error_label("UnknownTransactionCommitResult"):
                raise


@contextmanager
def tx(read=False):
    """One transaction: everything inside is saved, or nothing is. Writers take turns; read=True does not wait for them."""
    base = database()
    with client().start_session() as session:
        if read:
            session.start_transaction(read_concern=ReadConcern("snapshot"))
        else:
            _take_turn(session, base)
        try:
            yield _Transaction(base, session)
        except BaseException:
            session.abort_transaction()
            raise
        _commit(session)
