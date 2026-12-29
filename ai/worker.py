"""Writes the summary drafts with a model on this computer. Python only, nothing to install besides Ollama.

  python worker.py --site https://your-site --model gemma4:12b

It asks the site for the next summary to draft, gives it to Ollama here, and sends the draft back. The reports go from the
site to this computer and nowhere else. ALPHANODE_WORKER_KEY must be the same here and on the site. Stop it with Ctrl+C.
Any model that Ollama has can be used: change --model.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit


def post(url, body, headers=None, timeout=60):
    request = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(request, timeout=timeout) as r:
        return json.loads(r.read() or b"null")


def room(job):
    """How much text the model must hold, in tokens. Ollama cuts a longer text off without a word, so a report too long is refused.

    Hindi takes up to one token for two letters. A smaller size needs less memory.
    """
    need = sum(len(m["content"]) for m in job["messages"]) // 2 + 1500
    size = next((n for n in (8192, 16384, 32768) if need <= n), None)
    if not size:
        raise ValueError("The reports are too long for one draft. Please write this summary by hand.")
    return size


def write(ollama, model, job):
    """One draft. The schema makes Ollama answer in the form that the site expects."""
    r = post(ollama + "/api/chat", {"model": model, "messages": job["messages"], "format": job["schema"], "stream": False, "think": False,
                                    "options": {"temperature": 0.1, "num_ctx": room(job)}}, timeout=1800)
    return json.loads(r["message"]["content"])


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--site", required=True)
    p.add_argument("--model", required=True)
    p.add_argument("--ollama", default="http://127.0.0.1:11434")
    p.add_argument("--once", action="store_true", help="stop when there is nothing left to draft")
    args = p.parse_args()
    key = os.environ.get("ALPHANODE_WORKER_KEY", "")
    if not key:
        sys.exit("Set ALPHANODE_WORKER_KEY first.")
    site, local = urlsplit(args.site), ("localhost", "127.0.0.1")
    if site.scheme != "https" and site.hostname not in local:
        sys.exit("The site's address must start with https.")
    if urlsplit(args.ollama).hostname not in local:
        sys.exit("Ollama must run on this computer, so that the reports stay here.")
    headers = {"X-AlphaNode": "1", "Authorization": "Bearer " + key}
    base = args.site.rstrip("/") + "/api/drafts/"
    while True:
        try:
            job = post(base + "next", {}, headers)
            if job:
                print(f"Drafting {job['level']} {job['name']} {job['period']} ...", flush=True)
                try:
                    draft = write(args.ollama, args.model, job)
                except (ValueError, KeyError) as e:  # not the form we asked for, or too long: the site counts it as a failed try
                    print(f"  {e}", flush=True)
                    draft = None
                try:
                    done = post(base + "done", {k: job[k] for k in ("level", "name", "period", "source")} | {"model": args.model, "draft": draft}, headers)
                except urllib.error.HTTPError as e:
                    if e.code not in (404, 409):
                        raise
                    print("  the reports changed meanwhile, so this draft is dropped", flush=True)
                    continue
                print("  ready for review" if not done["problems"] else "  problems: " + " ".join(done["problems"]), flush=True)
                continue
        except urllib.error.HTTPError as e:
            if e.code in (401, 404):
                sys.exit("The site refused: is drafting turned on there, and is ALPHANODE_WORKER_KEY the same?")
            print(f"Error {e.code} from {e.url}, trying again in a minute.", flush=True)
        except OSError as e:
            print(f"Cannot reach the site or Ollama ({e}), trying again in a minute.", flush=True)
        if args.once:
            return
        time.sleep(60)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
