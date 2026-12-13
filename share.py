"""Create, list and revoke disposable share links for SEO board reports.

  python3 share.py create report.html --days 7   # prints the link to send
  python3 share.py list
  python3 share.py revoke TOKEN

Links are random, expire after --days, and can be revoked at any time.
Run on the VM, from the seo-board folder. The server reads ./shares.
"""
import argparse
import json
import os
import secrets
import shutil
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SHARES = os.environ.get("SHARES_DIR", os.path.join(HERE, "shares"))
DB = os.path.join(SHARES, "shares.json")
BASE = os.environ.get("SHARE_BASE_URL", "https://seo.tomlowndes.co.uk")


def load():
    if not os.path.exists(DB):
        return {}
    with open(DB, encoding="utf-8") as f:
        return json.load(f)


def save(data):
    os.makedirs(SHARES, exist_ok=True)
    tmp = DB + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)
    os.chmod(tmp, 0o644)
    os.replace(tmp, DB)


def create(args):
    token = secrets.token_urlsafe(24)
    name = token + ".html"
    os.makedirs(SHARES, exist_ok=True)
    shutil.copyfile(args.report, os.path.join(SHARES, name))
    os.chmod(os.path.join(SHARES, name), 0o644)
    data = load()
    expires = datetime.now(timezone.utc) + timedelta(days=args.days)
    data[token] = {"file": name, "expires": expires.isoformat(), "label": args.label or ""}
    save(data)
    print(f"{BASE}/s/{token}")
    print(f"Expires {expires.strftime('%-d %b %Y %H:%M')} UTC")


def list_(_args):
    data = load()
    now = datetime.now(timezone.utc)
    if not data:
        print("No share links.")
    for token, e in data.items():
        state = "active" if datetime.fromisoformat(e["expires"]) > now else "expired"
        print(f"{token}  {state:8}  until {e['expires'][:16]}  {e.get('label', '')}")


def revoke(args):
    data = load()
    entry = data.pop(args.token, None)
    if not entry:
        print("No such link.")
        return
    try:
        os.remove(os.path.join(SHARES, entry["file"]))
    except OSError:
        pass
    save(data)
    print("Revoked.")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create")
    c.add_argument("report", help="snapshot HTML, from the board's Save snapshot button")
    c.add_argument("--days", type=int, default=7)
    c.add_argument("--label", default="", help="your note, e.g. client name (kept only on this server)")
    c.set_defaults(fn=create)
    sub.add_parser("list").set_defaults(fn=list_)
    r = sub.add_parser("revoke")
    r.add_argument("token")
    r.set_defaults(fn=revoke)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
