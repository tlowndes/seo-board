"""SEO board server. Standard library only.

Routes:
  GET  /api/dr?domains=a.com,b.com   Domain Rating for up to 5 domains (cached 6 hours)
  GET  /api/settings                 is an Ahrefs key saved, and its last 4 characters
  POST /api/settings                 save the Ahrefs key (JSON: {"ahrefs_key": "..."})
  GET  /s/<token>                    a client share link (random, expiring, no login)

The Ahrefs key lives in DATA/settings.json (mode 600). It is never sent back in full.
Caddy and Authelia put a login in front of everything except /s/.
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(HERE, "public")
SHARES = os.environ.get("SHARES_DIR", os.path.join(HERE, "shares"))
DATA = os.environ.get("SEO_BOARD_DATA", os.path.join(HERE, "data"))
SETTINGS = os.path.join(DATA, "settings.json")
AHREFS_URL = "https://api.ahrefs.com/v3/public/domain-rating-free"
HOST = os.environ.get("SEO_BOARD_HOST", "127.0.0.1")
PORT = int(os.environ.get("SEO_BOARD_PORT", "8080"))
TTL = 6 * 60 * 60

DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")
KEY_RE = re.compile(r"^[A-Za-z0-9._\-]{16,200}$")
cache = {}  # domain -> (timestamp, domain_rating or None)


def load_settings():
    try:
        with open(SETTINGS, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def ahrefs_key():
    return (load_settings().get("ahrefs_key") or os.environ.get("AHREFS_API_KEY", "")).strip()


def save_ahrefs_key(key):
    os.makedirs(DATA, exist_ok=True)
    tmp = SETTINGS + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump({"ahrefs_key": key}, f)
    os.replace(tmp, SETTINGS)
    cache.clear()


def settings_status():
    key = ahrefs_key()
    return {"ahrefs_key_set": bool(key), "ahrefs_key_hint": key[-4:] if key else None}


def fetch_dr(domains):
    body = json.dumps({"targets": domains}).encode()
    req = urllib.request.Request(
        AHREFS_URL,
        data=body,
        method="POST",
        headers={
            "Authorization": "Bearer " + ahrefs_key(),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def domain_ratings(domains):
    now = time.time()
    todo = [d for d in domains if d not in cache or now - cache[d][0] > TTL]
    if todo:
        data = fetch_dr(todo)
        found = {}
        for t in data.get("domain_rating", {}).get("targets", []):
            found[str(t.get("target", "")).lower()] = t.get("domain_rating")
        for d in todo:
            cache[d] = (now, found.get(d))
    return {
        "domain_rating": {
            "targets": [{"target": d, "domain_rating": cache[d][1]} for d in domains]
        }
    }


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=PUBLIC, **kw)

    def log_message(self, fmt, *args):
        pass  # Caddy logs requests

    def send_json(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def serve_share(self, token):
        """Serve a shared report if the token exists, is not expired and is not revoked."""
        def gone():
            body = b"This link has expired or been revoked."
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        if not re.fullmatch(r"[A-Za-z0-9_-]{20,}", token):
            return gone()
        try:
            with open(os.path.join(SHARES, "shares.json"), encoding="utf-8") as f:
                entry = json.load(f).get(token)
        except (OSError, ValueError):
            entry = None
        if not entry:
            return gone()
        if datetime.now(timezone.utc) >= datetime.fromisoformat(entry["expires"]):
            return gone()
        try:
            with open(os.path.join(SHARES, entry["file"]), "rb") as f:
                raw = f.read()
        except OSError:
            return gone()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path.startswith("/s/"):
            return self.serve_share(url.path[3:])
        if url.path == "/api/settings":
            return self.send_json(200, settings_status())
        if url.path != "/api/dr":
            return super().do_GET()
        if not ahrefs_key():
            return self.send_json(503, {"error": {"message": "No Ahrefs key saved yet. Add one on the Settings page."}})
        raw = parse_qs(url.query).get("domains", [""])[0]
        domains = []
        for d in re.split(r"[,\s]+", raw.lower()):
            d = re.sub(r"^https?://", "", d).replace("www.", "", 1).split("/")[0]
            if d and d not in domains:
                domains.append(d)
        if not domains or len(domains) > 5 or not all(DOMAIN_RE.match(d) for d in domains):
            return self.send_json(400, {"error": {"message": "Enter 1 to 5 plain domain names."}})
        try:
            return self.send_json(200, domain_ratings(domains))
        except urllib.error.HTTPError as e:
            msg = "Ahrefs refused the request (HTTP %d). Check the key and plan on the Settings page." % e.code
            return self.send_json(502, {"error": {"message": msg}})
        except Exception:
            return self.send_json(502, {"error": {"message": "Couldn't reach Ahrefs. Try again shortly."}})

    def do_POST(self):
        if urlparse(self.path).path != "/api/settings":
            return self.send_json(404, {"error": {"message": "Not found."}})
        if "application/json" not in self.headers.get("Content-Type", ""):
            return self.send_json(415, {"error": {"message": "Send the key as JSON."}})
        try:
            length = min(int(self.headers.get("Content-Length", "0")), 4096)
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, TypeError):
            return self.send_json(400, {"error": {"message": "Could not read the request."}})
        key = str(body.get("ahrefs_key", "")).strip() if isinstance(body, dict) else ""
        if not KEY_RE.match(key):
            return self.send_json(400, {"error": {"message": "That doesn't look like an Ahrefs key."}})
        save_ahrefs_key(key)
        return self.send_json(200, settings_status())


if __name__ == "__main__":
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"SEO board on http://{HOST}:{PORT}")
    srv.serve_forever()
