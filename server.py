"""SEO board server. Standard library only, no installs needed.

Serves ./public and one API route:
  GET /api/dr?domains=example.co.uk,rival.com
  -> Ahrefs Domain Rating for up to 5 domains (server-side key, cached 6 hours)

Set AHREFS_API_KEY in the environment (see DEPLOY.md). Binds to 127.0.0.1 only;
Caddy handles HTTPS and the password in front of it.
"""
import json
import os
import re
import time
from datetime import datetime, timezone
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(HERE, "public")
SHARES = os.environ.get("SHARES_DIR", os.path.join(HERE, "shares"))
API_KEY = os.environ.get("AHREFS_API_KEY", "").strip()
AHREFS_URL = "https://api.ahrefs.com/v3/public/domain-rating-free"
PORT = int(os.environ.get("SEO_BOARD_PORT", "8080"))
TTL = 6 * 60 * 60

DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")
cache = {}  # domain -> (timestamp, domain_rating or None)


def fetch_dr(domains):
    body = json.dumps({"targets": domains}).encode()
    req = urllib.request.Request(
        AHREFS_URL,
        data=body,
        method="POST",
        headers={
            "Authorization": "Bearer " + API_KEY,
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
        pass  # keep the journal quiet; Caddy logs requests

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
        expires = datetime.fromisoformat(entry["expires"])
        if datetime.now(timezone.utc) >= expires:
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
        if url.path != "/api/dr":
            return super().do_GET()
        if not API_KEY:
            return self.send_json(503, {"error": {"message": "AHREFS_API_KEY is not set on the server."}})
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
            msg = "Ahrefs refused the request (HTTP %d). Check the API key and plan." % e.code
            return self.send_json(502, {"error": {"message": msg}})
        except Exception:
            return self.send_json(502, {"error": {"message": "Couldn't reach Ahrefs. Try again shortly."}})


if __name__ == "__main__":
    srv = ThreadingHTTPServer((os.environ.get("SEO_BOARD_HOST", "127.0.0.1"), PORT), Handler)
    print(f"SEO board on http://127.0.0.1:{PORT}")
    srv.serve_forever()
