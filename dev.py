"""Runs AlphaNode on your computer, for changing it in VS Code. In the terminal of VS Code:

  py dev.py        Windows
  python3 dev.py   Mac or Linux

The first time, it installs what is needed, asks for the MongoDB address and fills an empty database with made-up reports.
Then it runs the server and the screens until you press Ctrl+C. What you save is shown at once. frontend/dist, the copy of
the screens that Render uses, is kept up to date meanwhile.
"""
import os
import re
import secrets
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parent
BACKEND, FRONTEND = ROOT / "backend", ROOT / "frontend"
SETTINGS = Path.home() / ".alphanode.env"  # outside the project, because it holds the password of the database
PYTHON = ROOT / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
DATABASE = "alphanode_dev"  # not "alphanode", which the site on Render uses


def run(*command, folder=ROOT):
    if subprocess.run([str(c) for c in command], cwd=folder).returncode:
        sys.exit("\nThis step failed. The reason is in the lines above.")


def newer(source, mark):
    return not mark.exists() or source.stat().st_mtime > mark.stat().st_mtime


def install():
    if sys.version_info < (3, 10):
        sys.exit("AlphaNode needs Python 3.10 or newer: https://www.python.org/downloads")
    node = shutil.which("node")
    version = subprocess.run([node, "--version"], capture_output=True, text=True).stdout.strip() if node else ""
    if tuple(int(n) for n in re.findall(r"\d+", version)[:2]) < (22, 12):
        sys.exit(f"AlphaNode needs Node.js 22.12 or newer ({version or 'none was found'}). Install it, close VS Code and open it again:\n"
                 "  winget install OpenJS.NodeJS.LTS      or https://nodejs.org")
    if not PYTHON.exists():
        print("Preparing Python...")
        run(sys.executable, "-m", "venv", ROOT / ".venv")
    needs, done = BACKEND / "requirements.txt", ROOT / ".venv" / "installed"
    if newer(needs, done):
        print("Installing the Python packages. This takes a minute or two...")
        run(PYTHON, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", "-r", needs)
        done.touch()
    lock, done = FRONTEND / "package-lock.json", FRONTEND / "node_modules" / "installed"
    if newer(lock, done):
        print("Installing the packages of the screens...")
        run(shutil.which("npm"), "ci", "--no-audit", "--no-fund", folder=FRONTEND)
        done.touch()


def problem(url):
    """Why this address cannot be used, or nothing."""
    from pymongo import MongoClient
    from pymongo.errors import ConfigurationError, InvalidURI, OperationFailure, PyMongoError
    if not url.startswith(("mongodb://", "mongodb+srv://")):
        return "The address has to start with mongodb+srv://"
    if "<" in url or ">" in url:
        return "Put your password in place of <db_password>, without the < and >."
    print("Connecting to MongoDB...")
    try:
        with MongoClient(url, serverSelectionTimeoutMS=15_000) as con:
            con.get_default_database(DATABASE).users.find_one()
    except (InvalidURI, ValueError):
        return "The address is not complete, or the password has special characters. Choose a password of only letters and numbers in Atlas."
    except OperationFailure:
        return "MongoDB refused the username or the password. Check both in Atlas, under Database Access."
    except ConfigurationError:
        return "This cluster was not found. Copy the address from Atlas again, and check your internet connection."
    except PyMongoError:
        return "MongoDB does not answer. In Atlas, under Network Access, add your current IP address, wait a minute and try again."


def own_database(url):
    """The same address with a database of its own, so that nothing you try here reaches the live site."""
    parts = urlsplit(url)
    return urlunsplit(parts._replace(path="/" + DATABASE)) if parts.path in ("", "/", "/alphanode") else url


def address():
    """MONGODB_URL of the settings. Asks for it the first time, and when it no longer works."""
    from dotenv import dotenv_values, set_key
    url = os.environ.get("MONGODB_URL") or dotenv_values(SETTINGS).get("MONGODB_URL")
    why = problem(url) if url else ""
    if url and not why:
        return url
    if os.environ.get("MONGODB_URL"):
        sys.exit(f"\n{why}\nThe address is in the setting MONGODB_URL of this computer.")
    print(f"\n{why}\n" if why else "")
    print("Paste the MongoDB address from Atlas (Connect > Drivers), with your password in it, and press Enter. Ctrl+C stops.")
    while True:
        url = input("> ").strip().strip("\"'")
        why = problem(url)
        if not why:
            break
        print(f"\n{why}\nPaste the address again, or press Ctrl+C to stop.")
    url = own_database(url)
    set_key(SETTINGS, "MONGODB_URL", url)
    print(f"Saved in {SETTINGS}, outside the project, so that it does not go to GitHub.")
    return url


def sample(url):
    """Made-up people and reports, only in an empty database that is not the live one. Returns their password."""
    from dotenv import dotenv_values, set_key
    from pymongo import MongoClient
    password = secrets.token_hex(6)
    with MongoClient(url) as con:
        base = con.get_default_database(DATABASE)
        if base.users.find_one():
            known = dotenv_values(SETTINGS).get("SAMPLE_PASSWORD")
            if known or base.name != DATABASE:
                return known
            sys.path.insert(0, str(BACKEND))  # made on another computer or from an earlier folder: a new password for all
            import auth
            base.users.update_many({}, {"$set": {"password": auth.hash_password(password), "failures": 0, "locked_until": 0}})
            set_key(SETTINGS, "SAMPLE_PASSWORD", password)
            return password
        if base.name == "alphanode":
            sys.exit(f"The address in {SETTINGS} opens the database of the live site. Put /{DATABASE} at the end of it, before any ?")
    set_key(SETTINGS, "SAMPLE_PASSWORD", password)
    print("Filling the empty database with made-up reports. This can take a minute...")
    subprocess.run([PYTHON, "seed.py", "--password", password], cwd=BACKEND, check=True, stdout=subprocess.DEVNULL,
                   env={**os.environ, "MONGODB_URL": url})
    return password


def answers(port):
    with socket.socket() as s:
        return not s.connect_ex(("127.0.0.1", port))


def free_port():
    for port in range(8000, 8020):
        if not answers(port):
            return port
    sys.exit("The ports 8000 to 8019 are all in use.")


def main():
    url = address()
    password = sample(url)
    port = free_port()
    env = {**os.environ, "MONGODB_URL": url, "ALPHANODE_PORT": str(port)}
    vite = [shutil.which("node"), FRONTEND / "node_modules" / "vite" / "bin" / "vite.js"]
    if password:
        print(f"\nSign in as ADM-01, GM-01, ZIC-02 or AIC-007. Password: {password}   (unless you changed it)")
    print("The page opens in your browser. Press Ctrl+C here to stop.\n")
    jobs = []

    def start(folder, *command):
        jobs.append(subprocess.Popen([str(c) for c in command], cwd=folder, env=env))

    def fine():
        return all(job.poll() is None for job in jobs)

    try:
        start(BACKEND, PYTHON, "-m", "uvicorn", "main:app", "--port", port, "--reload")
        while fine() and not answers(port):  # the page needs the server
            time.sleep(.3)
        start(FRONTEND, *vite, "build", "--watch", "--logLevel", "warn")
        start(FRONTEND, *vite, "--open")
        while fine():
            time.sleep(.5)
        print("\nOne part has stopped. The reason is in the lines above.")
    except KeyboardInterrupt:  # Ctrl+C reaches the others too: they get a moment to stop by themselves
        until = time.time() + 5
        while time.time() < until and any(job.poll() is None for job in jobs):
            time.sleep(.1)
        raise
    finally:
        for job in jobs:
            if job.poll() is None:
                if os.name == "nt":  # with the processes that it started itself
                    subprocess.run(["taskkill", "/F", "/T", "/PID", str(job.pid)], capture_output=True)
                else:
                    job.terminate()
            job.wait()


if __name__ == "__main__":
    try:
        install()
        if Path(sys.prefix).resolve() == (ROOT / ".venv").resolve():
            main()
        else:
            sys.exit(subprocess.run([str(PYTHON), str(Path(__file__).resolve())]).returncode)
    except (KeyboardInterrupt, EOFError):
        print("\nStopped.")
