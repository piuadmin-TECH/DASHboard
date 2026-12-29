"""Locked backups of the database.

  python backup.py --new-key                         once: makes the backup key. Write it down in two places
  python backup.py --to E:\\AlphaNode F:\\AlphaNode    a locked copy in each folder. Safe while the app is running
  python backup.py --restore FILE --into NAME        opens a copy in a new, empty database with this name. The live one is
                                                     called alphanode. A copy only goes there right after
                                                     seed.py --empty, before anyone has used it

Of each folder, the newest copy of the last 30 days that have one and of the last 12 months is kept. Sign-ins that are open
are left out, so everyone signs in again after a restore. The Excel files are left out too: the app makes them again.
"""
import argparse
import hashlib
import io
import os
import re
import secrets
import sys
import zipfile
from datetime import datetime
from pathlib import Path

import bson
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from pymongo.errors import PyMongoError

import activity
import db
import rules

HEAD = b"ALPHANODE-BACKUP-2\n"
NAME = re.compile(r"alphanode-(\d{4}-\d{2}-\d{2})-(\d{6})\.locked")
DAYS, MONTHS = 30, 12
LETTERS = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # without the ones that look alike: I, O, 0, 1


class Problem(Exception):
    """Something the person can put right. Shown without a traceback."""


def key_file():
    return Path(os.environ.get("ALPHANODE_BACKUP_KEY") or Path(__file__).parent / "backup-key.txt")


def new_key():
    if key_file().exists():
        raise Problem(f"There is a key already: {key_file()}. Older copies need it, so it was not replaced.")
    key = "-".join("".join(secrets.choice(LETTERS) for _ in range(5)) for _ in range(6))
    key_file().write_text(key + "\n", encoding="ascii")
    return key


def _cipher(key, salt):
    plain = re.sub(r"[^A-Z0-9]", "", key.upper())
    return AESGCM(hashlib.scrypt(plain.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26, dklen=32))


def lock(data, key):
    salt, nonce = os.urandom(16), os.urandom(12)
    return HEAD + salt + nonce + _cipher(key, salt).encrypt(nonce, data, HEAD)


def unlock(data, key):
    if not data.startswith(HEAD):
        raise Problem("This is not an AlphaNode backup.")
    rest = data[len(HEAD):]
    try:
        return _cipher(key, rest[:16]).decrypt(rest[16:28], rest[28:], HEAD)
    except InvalidTag:
        raise Problem("The key is wrong, or the file is damaged.")


def pack():
    """Every collection as one ZIP, in memory: a whole and consistent copy, also while people are saving. The files in it are
    the ones that MongoDB's own mongorestore reads."""
    out = io.BytesIO()
    names = sorted(set(db.database().list_collection_names()) - {"sessions"})
    with db.tx(read=True) as c, zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        if not c.users.find_one():
            raise Problem("There are no people in this database, so there is nothing to keep.")
        for name in names:
            raw = c.raw(name).find({}).sort("_id")
            z.writestr(f"{name}.bson", b"".join(d.raw for d in raw))
    return out.getvalue()


def tidy(folder):
    """Deletes old copies made by this program. Other files in the folder are never touched."""
    copies = sorted((f for f in folder.iterdir() if NAME.fullmatch(f.name)), reverse=True)
    days, months = {}, {}
    for f in copies:
        day = NAME.fullmatch(f.name)[1]
        days.setdefault(day, f)
        months.setdefault(day[:7], f)
    keep = {*list(days.values())[:DAYS], *list(months.values())[:MONTHS]}
    for f in copies:
        if f not in keep:
            f.unlink()


def make(folders):
    """Writes a locked copy in each folder, and reads each one back. Returns the paths and the problems."""
    if not key_file().exists():
        raise Problem("Make the backup key first: python backup.py --new-key")
    key = key_file().read_text(encoding="ascii").strip()
    packed = pack()
    data = lock(packed, key)
    name = f"alphanode-{datetime.now(rules.IST):%Y-%m-%d-%H%M%S}.locked"
    done, problems = [], []
    for folder in map(Path, folders):
        try:
            if not folder.is_dir():  # not made here: a missing folder usually means that the disk is not connected
                raise Problem("the folder is not there. Is the disk connected?")
            temporary = folder / (name + ".tmp")
            temporary.write_bytes(data)
            if unlock(temporary.read_bytes(), key) != packed:
                raise Problem("the copy could not be read back.")
            os.replace(temporary, folder / name)
            tidy(folder)
            done.append(folder / name)
        except (OSError, Problem) as e:
            problems.append(f"{folder}: {e}")
    with db.tx() as c:
        if done:
            activity.add(c, "SYSTEM", "backup", f"{len(done)} of {len(folders)} places")
        if problems:
            activity.add(c, "SYSTEM", "backup_failed", "; ".join(problems))
    return done, problems


def in_use(base):
    """False when it is empty, or has only the first Super Admin who has not signed in yet."""
    return bool(base.users.find_one({"$or": [{"_id": {"$ne": "ADM-01"}}, {"must_change": False}]}))


def restore(file, name, key):
    """Returns the number of people, forms and approved forms."""
    packed = unlock(Path(file).read_bytes(), key)
    new = db.database(name)
    if in_use(new):
        raise Problem(f"The database {name} is in use. Choose a new name.")
    new.sessions.delete_many({})
    with zipfile.ZipFile(io.BytesIO(packed)) as z:
        for part in z.namelist():
            rows = bson.decode_all(z.read(part))
            collection = new[part.removesuffix(".bson")]
            collection.delete_many({})  # what a first start of the app puts there
            for i in range(0, len(rows), 500):
                collection.insert_many(rows[i:i + 500])
            if collection.count_documents({}) != len(rows):
                raise Problem("Not everything was saved. Try again with another name.")
    return {t: new[t].count_documents({}) for t in ("users", "forms", "approved_forms")}


def remove(name):
    """Removes a restored copy. Never the live database."""
    if name == db.database().name or not db.database(name).users.find_one():
        raise Problem(f"{name} is not a restored copy, so nothing was removed.")
    db.client().drop_database(name)


def main(args=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--new-key", action="store_true")
    p.add_argument("--to", nargs="+", metavar="FOLDER")
    p.add_argument("--restore", metavar="FILE")
    p.add_argument("--into", metavar="NAME")
    p.add_argument("--remove", metavar="NAME", help="removes the database of a practice")
    a = p.parse_args(args)
    try:
        if a.new_key:
            print(f"Backup key: {new_key()}\nWrite it down and keep it in two safe places, away from this computer.\n"
                  "Without it, no copy can be opened.")
        elif a.to:
            done, problems = make(a.to)
            for path in done:
                print(f"Saved: {path}")
            for text in problems:
                print(f"NOT SAVED: {text}", file=sys.stderr)
            return 1 if problems else 0
        elif a.restore and a.into:
            found = restore(a.restore, a.into, input("Backup key: "))
            print(f"The copy is good: {found['users']} people, {found['forms']} forms, {found['approved_forms']} approved.\n"
                  f"It is in the database {a.into}. After a practice, remove it: python backup.py --remove {a.into}")
        elif a.remove:
            remove(a.remove)
            print(f"Removed: {a.remove}")
        else:
            p.print_help()
            return 2
        return 0
    except (Problem, OSError, PyMongoError) as e:
        print(f"Stopped: {e}", file=sys.stderr)
        return 1
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
