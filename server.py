"""SEO board server. Standard library only.

Routes:
  GET  /api/sites                    list websites
  POST /api/sites                    add a website
  PATCH /api/sites/<slug>            rename a website or change its domain
  DELETE /api/sites/<slug>           remove a non-default website
  GET  /api/sites/<slug>/...         site-scoped copies of the routes below
  GET  /api/dr?domains=a.com,b.com   Domain Rating for up to 5 domains (cached 6 hours)
  GET  /api/settings                 redacted connection status
  POST /api/settings                 save keys and property IDs (JSON)
  GET  /api/dashboard/layout         saved Overview widget layout
  PUT  /api/dashboard/layout         save Overview widget layout (JSON)
  GET  /api/status                   which live sources are ready
  GET  /api/google/connect           start Google OAuth
  GET  /api/google/callback          OAuth redirect
  POST /api/google/disconnect        drop Google tokens
  GET  /api/google/properties        GA4 properties and Search Console sites
  GET  /api/ga4?range=28d            cached GA4 dashboard
  GET  /api/gsc?range=28d            cached Search Console dashboard
  GET  /api/clarity?days=3           cached Clarity insights
  POST /api/clarity/refresh          manual Clarity refresh, quota permitting
  GET  /api/reports                  monthly PDF packs and earlier reports
  GET  /api/reports/<filename>       stream one PDF (inline, or download with ?download=1)
  POST /api/reports/generate         ask n8n to generate a fresh PDF pack
  GET  /s/<token>                    a client share link (random, expiring, no login)

Unscoped /api routes use ?site=<slug>, or the default website when that is absent.
Secrets live in DATA/sites/<slug>/settings.json (mode 600). They are never sent back in full.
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
from urllib.parse import parse_qs, unquote, urlparse

import clarity_api
import google_api
import store

HERE = os.path.dirname(os.path.abspath(__file__))
PUBLIC = os.path.join(HERE, "public")
AHREFS_URL = "https://api.ahrefs.com/v3/public/domain-rating-free"
HOST = os.environ.get("SEO_BOARD_HOST", "127.0.0.1")
PORT = int(os.environ.get("SEO_BOARD_PORT", "8080"))
TTL = 6 * 60 * 60
DEFAULT_BASE = os.environ.get("SEO_BOARD_BASE_URL", "https://seo.tomlowndes.co.uk").rstrip("/")

DOMAIN_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)+$")
KEY_RE = re.compile(r"^[A-Za-z0-9._\-]{16,200}$")
CLARITY_TOKEN_RE = re.compile(r"^[A-Za-z0-9._\-]{16,2000}$")
PROJECT_RE = re.compile(r"^[A-Za-z0-9_-]{4,80}$")
CLIENT_ID_RE = re.compile(r"^[A-Za-z0-9._\-]{4,200}\.apps\.googleusercontent\.com$")
cache = {}  # domain -> (timestamp, domain_rating or None)


def fetch_dr(domains, site_slug=None):
    body = json.dumps({"targets": domains}).encode()
    req = urllib.request.Request(
        AHREFS_URL,
        data=body,
        method="POST",
        headers={
            "Authorization": "Bearer " + store.ahrefs_key(site_slug),
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode())


def domain_ratings(domains, site_slug=None):
    now = time.time()
    todo = [d for d in domains if d not in cache or now - cache[d][0] > TTL]
    if todo:
        data = fetch_dr(todo, site_slug)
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


def public_base(handler):
    configured = (os.environ.get("SEO_BOARD_BASE_URL") or "").strip().rstrip("/")
    if configured:
        return configured
    proto = (handler.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
    host = (handler.headers.get("X-Forwarded-Host") or handler.headers.get("Host") or "").split(",")[0].strip()
    if proto not in ("http", "https"):
        proto = "https" if host.endswith("tomlowndes.co.uk") else "http"
    if host:
        return proto + "://" + host
    return DEFAULT_BASE


def redirect_uri(handler):
    return public_base(handler) + "/api/google/callback"


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *a, **kw):
        super().__init__(*a, directory=PUBLIC, **kw)

    def log_message(self, fmt, *args):
        pass  # Caddy logs requests

    def end_headers(self):
        self.send_header("X-Robots-Tag", "noindex, nofollow")
        super().end_headers()

    def send_json(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def send_redirect(self, location):
        self.send_response(302)
        self.send_header("Location", location)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", "0")
        self.end_headers()

    def read_json_body(self, limit=16384, reject_oversize=False):
        if "application/json" not in self.headers.get("Content-Type", ""):
            self.send_json(415, {"error": {"message": "Send JSON."}})
            return None
        try:
            raw_len = int(self.headers.get("Content-Length", "0"))
            if reject_oversize and raw_len > limit:
                self.send_json(400, {"error": {"message": "That request is too large."}})
                return None
            length = min(raw_len, limit)
            body = json.loads(self.rfile.read(length) or b"{}")
        except (ValueError, TypeError):
            self.send_json(400, {"error": {"message": "Could not read the request."}})
            return None
        if not isinstance(body, dict):
            self.send_json(400, {"error": {"message": "Could not read the request."}})
            return None
        return body

    def api_error(self, err):
        payload = {"error": {"message": err.message}}
        if getattr(err, "connected", None) is False:
            payload["connected"] = False
        if getattr(err, "status", 500) == 200:
            return self.send_json(200, {"connected": False, "message": err.message})
        return self.send_json(err.status, payload)

    def site_error(self, err):
        return self.send_json(err.status, {"error": {"message": err.message}})

    def resolve_request_site(self, qs, path_slug=None):
        if path_slug is not None:
            return store.resolve_site(unquote(path_slug), explicit=True)
        raw = (qs.get("site") or [""])[0].strip()
        if raw:
            return store.resolve_site(raw, explicit=True)
        return store.default_site()

    def settings_redirect(self, site_slug, google=None):
        query = []
        if site_slug:
            query.append("site=" + site_slug)
        if google:
            query.append("google=" + google)
        suffix = ("?" + "&".join(query)) if query else ""
        return "/settings.html" + suffix

    def serve_share(self, token):
        """Serve a shared report if the token exists, is not expired and is not revoked."""
        def gone():
            body = b"This link has expired or been revoked."
            self.send_response(404)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        if not re.fullmatch(r"[A-Za-z0-9_-]{20,}", token):
            return gone()
        shares = store.shares_dir()
        try:
            with open(os.path.join(shares, "shares.json"), encoding="utf-8") as f:
                entry = json.load(f).get(token)
        except (OSError, ValueError):
            entry = None
        if not entry:
            return gone()
        if datetime.now(timezone.utc) >= datetime.fromisoformat(entry["expires"]):
            return gone()
        try:
            with open(os.path.join(shares, entry["file"]), "rb") as f:
                raw = f.read()
        except OSError:
            return gone()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        url = urlparse(self.path)
        path = url.path
        qs = parse_qs(url.query)
        if path.startswith("/s/"):
            return self.serve_share(path[3:])
        if path == "/api/google/callback":
            return self.google_callback(qs)
        if path == "/api/sites":
            store.ensure_sites()
            return self.send_json(200, store.list_sites())
        site_slug = None
        rest = path
        if path.startswith("/api/sites/"):
            parts = path.split("/")
            # /api/sites/<slug>/...
            if len(parts) < 4 or not parts[3]:
                return self.send_json(404, {"error": {"message": "Not found."}})
            try:
                site_slug = self.resolve_request_site(qs, parts[3])
            except store.SiteError as e:
                return self.site_error(e)
            rest = "/" + "/".join(parts[4:]) if len(parts) > 4 else "/"
            if rest == "/":
                return self.send_json(200, store.get_site(site_slug))
            path = "/api" + rest if rest.startswith("/") else "/api/" + rest
        elif path.startswith("/api/"):
            try:
                site_slug = self.resolve_request_site(qs)
            except store.SiteError as e:
                return self.site_error(e)
        if path == "/api/settings":
            return self.send_json(200, store.public_settings(redirect_uri(self), site_slug))
        if path == "/api/dashboard/layout":
            return self.send_json(200, store.load_dashboard(site_slug))
        if path == "/api/status":
            return self.send_json(200, store.source_status(site_slug))
        if path == "/api/google/connect":
            return self.google_connect(site_slug)
        if path == "/api/google/properties":
            return self.google_properties(site_slug)
        if path == "/api/ga4":
            return self.live_google("ga4", qs, site_slug)
        if path == "/api/gsc":
            return self.live_google("gsc", qs, site_slug)
        if path == "/api/clarity":
            return self.live_clarity(qs, force=False, site_slug=site_slug)
        if path == "/api/reports":
            return self.send_json(200, store.reports_payload(site_slug=site_slug))
        if path.startswith("/api/reports/"):
            return self.serve_report(path[len("/api/reports/"):], qs, site_slug)
        if path != "/api/dr":
            if path.startswith("/api/"):
                return self.send_json(404, {"error": {"message": "Not found."}})
            return super().do_GET()
        return self.live_dr(qs, site_slug)

    def live_dr(self, qs, site_slug):
        if not store.ahrefs_key(site_slug):
            return self.send_json(503, {"error": {"message": "No Ahrefs key saved yet. Ahrefs is optional; add a key in Settings if you want Domain Rating."}})
        raw = qs.get("domains", [""])[0]
        domains = []
        for d in re.split(r"[,\s]+", raw.lower()):
            d = re.sub(r"^https?://", "", d).replace("www.", "", 1).split("/")[0]
            if d and d not in domains:
                domains.append(d)
        if not domains or len(domains) > 5 or not all(DOMAIN_RE.match(d) for d in domains):
            return self.send_json(400, {"error": {"message": "Enter 1 to 5 plain domain names."}})
        try:
            return self.send_json(200, domain_ratings(domains, site_slug))
        except urllib.error.HTTPError as e:
            msg = "Ahrefs refused the request (HTTP %d). Check the key and plan in Settings." % e.code
            return self.send_json(502, {"error": {"message": msg}})
        except Exception:
            return self.send_json(502, {"error": {"message": "Couldn't reach Ahrefs. Try again shortly."}})

    def google_connect(self, site_slug=None):
        try:
            slug = site_slug or store.default_site()
            state = google_api.new_oauth_state(slug)
            location = google_api.auth_url(redirect_uri(self), state, slug)
        except store.SiteError as e:
            return self.site_error(e)
        except google_api.ApiError:
            return self.send_redirect(self.settings_redirect(site_slug or store.default_site(), "error"))
        return self.send_redirect(location)

    def google_callback(self, qs):
        site_slug = None
        state = (qs.get("state") or [""])[0]
        if qs.get("error"):
            consumed = google_api.consume_oauth_state(state) if state else False
            site_slug = consumed if consumed else store.default_site()
            return self.send_redirect(self.settings_redirect(site_slug, "denied"))
        code = (qs.get("code") or [""])[0]
        consumed = google_api.consume_oauth_state(state)
        if not consumed:
            return self.send_redirect(self.settings_redirect(store.default_site(), "state"))
        site_slug = consumed
        if not code:
            return self.send_redirect(self.settings_redirect(site_slug, "error"))
        try:
            google_api.exchange_code(code, redirect_uri(self), site_slug)
        except google_api.ApiError:
            return self.send_redirect(self.settings_redirect(site_slug, "error"))
        return self.send_redirect(self.settings_redirect(site_slug, "connected"))

    def google_properties(self, site_slug=None):
        if not google_api.google_connected(site_slug):
            return self.send_json(200, {"connected": False, "properties": [], "sites": []})
        try:
            return self.send_json(200, {
                "connected": True,
                "properties": google_api.list_ga4_properties(site_slug),
                "sites": google_api.list_gsc_sites(site_slug),
            })
        except google_api.ApiError as e:
            return self.send_json(200, {
                "connected": e.connected is not False,
                "properties": [],
                "sites": [],
                "message": e.message,
            })

    def live_google(self, kind, qs, site_slug=None):
        try:
            range_key = google_api.parse_range((qs.get("range") or ["28d"])[0])
            data = (
                google_api.ga4_dashboard(range_key, site_slug)
                if kind == "ga4"
                else google_api.gsc_dashboard(range_key, site_slug)
            )
            return self.send_json(200, data)
        except google_api.ApiError as e:
            return self.api_error(e)

    def live_clarity(self, qs, force, site_slug=None):
        try:
            days = int((qs.get("days") or ["3"])[0])
        except ValueError:
            return self.send_json(400, {"error": {"message": "Clarity days must be 1, 2 or 3."}})
        try:
            return self.send_json(200, clarity_api.dashboard(days=days, force=force, site_slug=site_slug))
        except clarity_api.ClarityError as e:
            if e.status == 429:
                cached = clarity_api._read_cache(site_slug)
                if cached:
                    info = {
                        "connected": True,
                        "cached": True,
                        "stale": True,
                        "message": e.message,
                        "summary": cached.get("summary") or {},
                        "pages": cached.get("pages") or [],
                        "fetched_at": cached.get("fetched_at"),
                        "quota_remaining": clarity_api.remaining(site_slug),
                        "quota_limit": clarity_api.DAILY_LIMIT,
                    }
                    return self.send_json(200, info)
            return self.api_error(e)

    def _split_site_path(self, path, qs):
        if path == "/api/sites":
            return None, path
        if path.startswith("/api/sites/"):
            parts = path.split("/")
            if len(parts) < 4 or not parts[3]:
                raise store.SiteError(404, "Not found.")
            slug = self.resolve_request_site(qs, parts[3])
            rest = "/" + "/".join(parts[4:]) if len(parts) > 4 else "/"
            mapped = "/api" + rest if rest.startswith("/") else "/api/" + rest
            return slug, mapped
        if path.startswith("/api/"):
            return self.resolve_request_site(qs), path
        return None, path

    def do_POST(self):
        url = urlparse(self.path)
        path = url.path
        qs = parse_qs(url.query)
        if path == "/api/sites":
            return self.create_site()
        try:
            site_slug, path = self._split_site_path(path, qs)
        except store.SiteError as e:
            return self.site_error(e)
        if path == "/api/settings":
            return self.save_settings(site_slug)
        if path == "/api/google/disconnect":
            google_api.disconnect(site_slug)
            return self.send_json(200, store.public_settings(redirect_uri(self), site_slug))
        if path == "/api/clarity/refresh":
            body = self.read_json_body()
            if body is None:
                return
            days = body.get("days", 3)
            return self.live_clarity({"days": [str(days)]}, force=True, site_slug=site_slug)
        if path == "/api/reports/generate":
            return self.generate_reports(site_slug)
        return self.send_json(404, {"error": {"message": "Not found."}})

    def do_PATCH(self):
        url = urlparse(self.path)
        path = url.path
        qs = parse_qs(url.query)
        if not path.startswith("/api/sites/"):
            return self.send_json(404, {"error": {"message": "Not found."}})
        parts = path.split("/")
        if len(parts) != 4 or not parts[3]:
            return self.send_json(404, {"error": {"message": "Not found."}})
        try:
            slug = self.resolve_request_site(qs, parts[3])
        except store.SiteError as e:
            return self.site_error(e)
        body = self.read_json_body()
        if body is None:
            return
        try:
            site = store.update_site(
                slug,
                name=body.get("name") if "name" in body else None,
                domain=body.get("domain") if "domain" in body else None,
            )
        except store.SiteError as e:
            return self.site_error(e)
        return self.send_json(200, {"site": site, "sites": store.list_sites()["sites"]})

    def do_DELETE(self):
        url = urlparse(self.path)
        path = url.path
        qs = parse_qs(url.query)
        if not path.startswith("/api/sites/"):
            return self.send_json(404, {"error": {"message": "Not found."}})
        parts = path.split("/")
        if len(parts) != 4 or not parts[3]:
            return self.send_json(404, {"error": {"message": "Not found."}})
        try:
            slug = self.resolve_request_site(qs, parts[3])
            payload = store.delete_site(slug)
        except store.SiteError as e:
            return self.site_error(e)
        return self.send_json(200, payload)

    def create_site(self):
        body = self.read_json_body()
        if body is None:
            return
        try:
            site = store.create_site(body.get("name"), body.get("domain") or "", body.get("slug"))
        except store.SiteError as e:
            return self.site_error(e)
        return self.send_json(201, {"site": site, "sites": store.list_sites()["sites"]})

    def save_settings(self, site_slug=None):
        body = self.read_json_body()
        if body is None:
            return
        updates = {}
        try:
            if "ahrefs_key" in body:
                key = str(body.get("ahrefs_key") or "").strip()
                if key:
                    if not KEY_RE.match(key):
                        return self.send_json(400, {"error": {"message": "That doesn't look like an Ahrefs key."}})
                    updates["ahrefs_key"] = key
                    cache.clear()
            if "google_client_id" in body:
                cid = str(body.get("google_client_id") or "").strip()
                if cid:
                    if not CLIENT_ID_RE.match(cid):
                        return self.send_json(400, {"error": {"message": "That doesn't look like a Google OAuth client ID."}})
                    updates["google_client_id"] = cid
            if "google_client_secret" in body:
                secret = str(body.get("google_client_secret") or "").strip()
                if secret:
                    if len(secret) < 8 or len(secret) > 200:
                        return self.send_json(400, {"error": {"message": "That doesn't look like a Google client secret."}})
                    updates["google_client_secret"] = secret
            if "ga4_property_id" in body:
                updates["ga4_property_id"] = google_api.normalise_ga4_property(body.get("ga4_property_id"))
            if "gsc_site_url" in body:
                raw = str(body.get("gsc_site_url") or "").strip()
                updates["gsc_site_url"] = google_api.normalise_gsc_site(raw) if raw else ""
            if "clarity_token" in body:
                token = str(body.get("clarity_token") or "").strip()
                if token:
                    if not CLARITY_TOKEN_RE.match(token):
                        return self.send_json(400, {"error": {"message": "That doesn't look like a Clarity API token."}})
                    updates["clarity_token"] = token
            if "clarity_project_id" in body:
                pid = str(body.get("clarity_project_id") or "").strip()
                if pid and not PROJECT_RE.match(pid):
                    return self.send_json(400, {"error": {"message": "That doesn't look like a Clarity project ID."}})
                updates["clarity_project_id"] = pid
            if "n8n_pdf_webhook_url" in body:
                hook = str(body.get("n8n_pdf_webhook_url") or "").strip()
                if hook and not re.match(r"^https?://[^\s]+$", hook, re.I):
                    return self.send_json(400, {"error": {"message": "Enter a full PDF webhook URL, starting with https://."}})
                updates["n8n_pdf_webhook_url"] = hook
            if "n8n_pdf_webhook_secret" in body:
                secret = str(body.get("n8n_pdf_webhook_secret") or "").strip()
                if secret:
                    if len(secret) < 8 or len(secret) > 200:
                        return self.send_json(400, {"error": {"message": "That PDF webhook secret is too short or too long."}})
                    updates["n8n_pdf_webhook_secret"] = secret
        except ValueError as e:
            return self.send_json(400, {"error": {"message": str(e)}})
        if updates:
            store.save_settings(updates, site_slug)
        return self.send_json(200, store.public_settings(redirect_uri(self), site_slug))

    def serve_report(self, raw_name, qs, site_slug=None):
        name = unquote(raw_name or "")
        try:
            path = store.resolve_report_file(name, site_slug=site_slug)
        except store.SiteError as e:
            return self.site_error(e)
        except ValueError:
            return self.send_json(400, {"error": "That report name is not valid."})
        if not path:
            return self.send_json(404, {"error": "That report was not found."})
        try:
            size = os.path.getsize(path)
            handle = open(path, "rb")
        except OSError:
            return self.send_json(404, {"error": "That report was not found."})
        download = (qs.get("download") or [""])[0] in ("1", "true", "yes")
        disposition = "attachment" if download else "inline"
        self.send_response(200)
        self.send_header("Content-Type", "application/pdf")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Disposition", '%s; filename="%s"' % (disposition, name))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(size))
        self.end_headers()
        try:
            while True:
                chunk = handle.read(65536)
                if not chunk:
                    break
                self.wfile.write(chunk)
        finally:
            handle.close()

    def generate_reports(self, site_slug=None):
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
        except ValueError:
            length = 0
        if length > 0:
            self.rfile.read(min(length, 16384))
        url, secret = store.pdf_webhook(site_slug)
        if not url:
            return self.send_json(503, {"error": "PDF generation is not configured yet."})
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        if secret:
            headers["X-SEO-Board-Token"] = secret
        req = urllib.request.Request(url, data=b"{}", method="POST", headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                code = getattr(resp, "status", None) or resp.getcode()
                if not (200 <= int(code) < 300):
                    return self.send_json(502, {"error": "The PDF service did not accept the request. Try again shortly."})
        except urllib.error.HTTPError:
            return self.send_json(502, {"error": "The PDF service did not accept the request. Try again shortly."})
        except Exception:
            return self.send_json(502, {"error": "Could not reach the PDF service. Try again shortly."})
        return self.send_json(202, {"ok": True, "message": "PDF run started. Checking for new reports…"})

    def do_PUT(self):
        url = urlparse(self.path)
        path = url.path
        qs = parse_qs(url.query)
        try:
            site_slug, path = self._split_site_path(path, qs)
        except store.SiteError as e:
            return self.site_error(e)
        if path == "/api/dashboard/layout":
            return self.save_dashboard(site_slug)
        return self.send_json(404, {"error": {"message": "Not found."}})

    def save_dashboard(self, site_slug=None):
        body = self.read_json_body(limit=32768, reject_oversize=True)
        if body is None:
            return
        try:
            saved = store.save_dashboard(body, site_slug)
        except ValueError as e:
            return self.send_json(400, {"error": {"message": str(e)}})
        return self.send_json(200, saved)


if __name__ == "__main__":
    os.makedirs(store.data_dir(), exist_ok=True)
    store.ensure_sites()
    srv = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"SEO board on http://{HOST}:{PORT}")
    srv.serve_forever()
