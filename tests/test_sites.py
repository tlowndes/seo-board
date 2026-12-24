"""Multi-site registry, migration, isolation, OAuth binding and reports."""
import json
import os
import tempfile
import threading
import time
import unittest
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import clarity_api
import google_api
import server
import store


PDF_BYTES = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def write_pdf(folder, name):
    os.makedirs(folder, exist_ok=True)
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(PDF_BYTES)
    return path


class SiteStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "data")
        self.reports = os.path.join(self.tmp.name, "reports")
        os.makedirs(self.data)
        os.makedirs(self.reports)
        os.environ["SEO_BOARD_DATA"] = self.data
        os.environ["REPORTS_DIR"] = self.reports
        os.environ.pop("N8N_PDF_WEBHOOK_URL", None)
        os.environ.pop("N8N_PDF_WEBHOOK_SECRET", None)
        os.environ.pop("AHREFS_API_KEY", None)

    def tearDown(self):
        self.tmp.cleanup()

    def test_slug_validation_and_traversal(self):
        self.assertTrue(store.valid_slug("tomlowndes"))
        self.assertTrue(store.valid_slug("example-client"))
        for bad in ("", "Tom", "has.dot", "a/b", "../x", "..", "foo_bar", "-lead", "a" * 41, "sites", "api"):
            self.assertFalse(store.valid_slug(bad), bad)
        store.ensure_sites()
        with self.assertRaises(store.SiteError) as ctx:
            store.site_dir("../etc")
        self.assertEqual(ctx.exception.status, 400)
        with self.assertRaises(store.SiteError):
            store.resolve_site("missing-site", explicit=True)

    def test_clean_boot_without_legacy_files(self):
        registry = store.ensure_sites()
        self.assertEqual(registry["default_site"], "tomlowndes")
        self.assertEqual(registry["sites"][0]["slug"], "tomlowndes")
        self.assertEqual(registry["sites"][0]["name"], "Tom Lowndes")
        self.assertEqual(registry["sites"][0]["domain"], "tomlowndes.co.uk")
        self.assertTrue(os.path.isdir(os.path.join(self.data, "sites", "tomlowndes")))
        self.assertFalse(os.path.exists(os.path.join(self.data, "settings.json")))
        self.assertEqual(store.load_settings() , {})

    def test_legacy_migration_copies_and_leaves_originals(self):
        settings = {
            "gsc_site_url": "sc-domain:tomlowndes.co.uk",
            "google_refresh_token": "legacy-refresh",
            "ahrefs_key": "legacy-ahrefs-key-1234",
        }
        store.atomic_write(os.path.join(self.data, "settings.json"), settings, 0o600)
        store.atomic_write(os.path.join(self.data, "dashboard.json"), {
            "widgets": [{"id": "notes", "type": "notes", "size": "full", "text": "Keep me"}]
        }, 0o600)
        store.atomic_write(os.path.join(self.data, "clarity_cache.json"), {"summary": {"sessions": 3}}, 0o600)
        store.atomic_write(os.path.join(self.data, "clarity_quota.json"), {"date": "2026-12-24", "count": 2}, 0o600)
        cache = os.path.join(self.data, "cache")
        os.makedirs(cache)
        store.atomic_write(os.path.join(cache, "ga4_demo.json"), {"saved_at": 1, "payload": {"ok": True}}, 0o600)

        store.ensure_sites()
        dest = os.path.join(self.data, "sites", "tomlowndes")
        self.assertTrue(os.path.isfile(os.path.join(self.data, "settings.json")))
        self.assertTrue(os.path.isfile(os.path.join(dest, "settings.json")))
        self.assertEqual(oct(os.stat(os.path.join(dest, "settings.json")).st_mode & 0o777), "0o600")
        self.assertEqual(store.load_settings()["google_refresh_token"], "legacy-refresh")
        self.assertEqual(store.load_dashboard()["widgets"][0]["text"], "Keep me")
        self.assertTrue(os.path.isfile(os.path.join(dest, "clarity_cache.json")))
        self.assertTrue(os.path.isfile(os.path.join(dest, "cache", "ga4_demo.json")))
        self.assertEqual(store.list_sites()["sites"][0]["domain"], "tomlowndes.co.uk")
        with open(os.path.join(self.data, "settings.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["google_refresh_token"], "legacy-refresh")

    def test_settings_dashboard_notes_and_clarity_isolation(self):
        store.ensure_sites()
        other = store.create_site("Example Client", "example-client.test", "example-client")
        self.assertEqual(other["slug"], "example-client")
        store.save_settings({"clarity_token": "token-aaaa-1111", "ga4_property_id": "11111"}, "tomlowndes")
        store.save_settings({"clarity_token": "token-bbbb-2222", "ga4_property_id": "22222"}, "example-client")
        self.assertEqual(store.load_settings("tomlowndes")["clarity_token"], "token-aaaa-1111")
        self.assertEqual(store.load_settings("example-client")["ga4_property_id"], "22222")
        self.assertNotEqual(store.settings_path("tomlowndes"), store.settings_path("example-client"))

        store.save_dashboard({
            "widgets": [{"id": "notes", "type": "notes", "size": "full", "text": "Site A notes"}]
        }, "tomlowndes")
        store.save_dashboard({
            "widgets": [{"id": "notes", "type": "notes", "size": "full", "text": "Site B notes"}]
        }, "example-client")
        self.assertEqual(store.load_dashboard("tomlowndes")["widgets"][0]["text"], "Site A notes")
        self.assertEqual(store.load_dashboard("example-client")["widgets"][0]["text"], "Site B notes")

        store.atomic_write(clarity_api.cache_path("tomlowndes"), {"summary": {"sessions": 9}, "days": 3}, 0o600)
        store.atomic_write(clarity_api.quota_path("tomlowndes"), {"date": clarity_api._today(), "count": 4}, 0o600)
        self.assertFalse(clarity_api._read_cache("example-client"))
        self.assertEqual(clarity_api.quota_state("example-client")["count"], 0)
        self.assertEqual(clarity_api.quota_state("tomlowndes")["count"], 4)

        ga4_a = google_api._cache_key("ga4v2", "11111", "28d", site_slug="tomlowndes")
        ga4_b = google_api._cache_key("ga4v2", "11111", "28d", site_slug="example-client")
        self.assertNotEqual(ga4_a, ga4_b)
        google_api._cache_put(ga4_a, {"connected": True, "property_id": "11111"})
        self.assertIsNone(google_api._cache_get(ga4_b))
        self.assertTrue(ga4_a.startswith(store.cache_dir("tomlowndes")))
        self.assertTrue(ga4_b.startswith(store.cache_dir("example-client")))

    def test_oauth_state_binds_to_starting_site(self):
        store.ensure_sites()
        store.create_site("Example Client", slug="example-client")
        store.save_settings({
            "google_client_id": "a.apps.googleusercontent.com",
            "google_client_secret": "secret-aaa",
        }, "tomlowndes")
        store.save_settings({
            "google_client_id": "b.apps.googleusercontent.com",
            "google_client_secret": "secret-bbb",
        }, "example-client")
        state = google_api.new_oauth_state("example-client")
        saved = store.read_json(google_api.states_path(), {})
        self.assertEqual(saved[state]["site"], "example-client")
        site = google_api.consume_oauth_state(state)
        self.assertEqual(site, "example-client")

        def fake_form(url, fields):
            self.assertEqual(fields["client_id"], "b.apps.googleusercontent.com")
            return 200, {
                "access_token": "access-b",
                "refresh_token": "refresh-b",
                "expires_in": 3600,
            }

        with mock.patch.object(google_api, "_form", side_effect=fake_form), mock.patch.object(google_api, "fetch_email", return_value="b@example.test"):
            google_api.exchange_code("code-b", "https://seo.example/api/google/callback", site)
        self.assertEqual(store.load_settings("example-client")["google_refresh_token"], "refresh-b")
        self.assertFalse(store.load_settings("tomlowndes").get("google_refresh_token"))
        self.assertEqual(store.load_settings("example-client")["google_email"], "b@example.test")

    def test_reports_isolation_and_webhook_fallback(self):
        store.ensure_sites()
        store.create_site("Example Client", slug="example-client")
        write_pdf(self.reports, "monthly-report-2026-12-20-seo.pdf")
        write_pdf(os.path.join(self.reports, "example-client"), "client-report-2026-12-20.pdf")
        write_pdf(os.path.join(self.reports, "nested"), "monthly-report-2026-12-21-seo.pdf")

        default_names = [row["name"] for row in store.list_reports(site_slug="tomlowndes")]
        self.assertEqual(default_names, ["monthly-report-2026-12-20-seo.pdf"])
        other_names = [row["name"] for row in store.list_reports(site_slug="example-client")]
        self.assertEqual(other_names, ["client-report-2026-12-20.pdf"])
        self.assertIsNone(store.resolve_report_file("monthly-report-2026-12-20-seo.pdf", site_slug="example-client"))
        self.assertTrue(store.resolve_report_file("monthly-report-2026-12-20-seo.pdf", site_slug="tomlowndes"))

        os.environ["N8N_PDF_WEBHOOK_URL"] = "https://n8n.example/default"
        os.environ["N8N_PDF_WEBHOOK_SECRET"] = "default-secret"
        self.assertEqual(store.pdf_webhook("tomlowndes")[0], "https://n8n.example/default")
        self.assertEqual(store.pdf_webhook("example-client"), ("", ""))
        store.save_settings({
            "n8n_pdf_webhook_url": "https://n8n.example/client",
            "n8n_pdf_webhook_secret": "client-secret-99",
        }, "example-client")
        self.assertEqual(store.pdf_webhook("example-client"), ("https://n8n.example/client", "client-secret-99"))
        public = store.public_settings(site_slug="example-client")
        dumped = json.dumps(public)
        self.assertNotIn("client-secret-99", dumped)
        self.assertTrue(public["n8n_pdf_webhook_secret_set"])
        self.assertEqual(public["n8n_pdf_webhook_secret_hint"], "t-99")

    def test_cannot_delete_default_or_last_site(self):
        store.ensure_sites()
        with self.assertRaises(store.SiteError) as ctx:
            store.delete_site("tomlowndes")
        self.assertIn("default", ctx.exception.message.lower())
        store.create_site("Example Client", slug="example-client")
        store.delete_site("example-client")
        self.assertIsNone(store.get_site("example-client"))
        self.assertFalse(os.path.isdir(os.path.join(self.data, "sites", "example-client")))
        self.assertEqual(store.default_site(), "tomlowndes")


class _N8nStub:
    def __init__(self):
        self.calls = []
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                length = int(self.headers.get("Content-Length", "0") or 0)
                body = self.rfile.read(length)
                parent.calls.append({
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body,
                })
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.end_headers()
                self.wfile.write(b'{"ok":true}')

            def log_message(self, fmt, *args):
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self):
        return "http://127.0.0.1:%d/webhook/seo-board-pdf" % self.port

    def close(self):
        self.httpd.shutdown()


class SiteHttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = os.path.join(cls.tmp.name, "data")
        cls.shares = os.path.join(cls.tmp.name, "shares")
        cls.reports = os.path.join(cls.tmp.name, "reports")
        os.makedirs(cls.data)
        os.makedirs(cls.shares)
        os.makedirs(cls.reports)
        os.environ["SEO_BOARD_DATA"] = cls.data
        os.environ["SHARES_DIR"] = cls.shares
        os.environ["REPORTS_DIR"] = cls.reports
        os.environ.pop("N8N_PDF_WEBHOOK_URL", None)
        os.environ.pop("N8N_PDF_WEBHOOK_SECRET", None)
        write_pdf(cls.reports, "monthly-report-2026-12-20-seo.pdf")
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()
        os.environ.pop("N8N_PDF_WEBHOOK_URL", None)
        os.environ.pop("N8N_PDF_WEBHOOK_SECRET", None)

    def request(self, method, path, obj=None):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=8)
        body = None
        headers = {}
        if obj is not None:
            raw = json.dumps(obj).encode()
            body = raw
            headers = {"Content-Type": "application/json", "Content-Length": str(len(raw))}
        conn.request(method, path, body=body, headers=headers)
        res = conn.getresponse()
        payload = res.read()
        conn.close()
        return res.status, payload

    def test_crud_legacy_aliases_and_bad_slugs(self):
        status, body = self.request("GET", "/api/sites")
        self.assertEqual(status, 200)
        listed = json.loads(body)
        self.assertEqual(listed["default_site"], "tomlowndes")
        self.assertEqual(listed["sites"][0]["slug"], "tomlowndes")

        status, body = self.request("POST", "/api/sites", {"name": "Example Client", "domain": "example-client.test"})
        self.assertEqual(status, 201, body.decode())
        created = json.loads(body)
        self.assertEqual(created["site"]["slug"], "example-client")

        status, body = self.request("PATCH", "/api/sites/example-client", {"name": "Example Ltd", "domain": "example.co.uk"})
        self.assertEqual(status, 200, body.decode())
        self.assertEqual(json.loads(body)["site"]["name"], "Example Ltd")

        status, body = self.request("POST", "/api/settings", {"clarity_project_id": "projAAAA"})
        self.assertEqual(status, 200)
        status, body = self.request("GET", "/api/settings")
        self.assertEqual(json.loads(body)["clarity_project_id"], "projAAAA")
        status, body = self.request("GET", "/api/sites/tomlowndes/settings")
        self.assertEqual(json.loads(body)["clarity_project_id"], "projAAAA")
        status, body = self.request("GET", "/api/sites/example-client/settings")
        self.assertIsNone(json.loads(body)["clarity_project_id"])

        status, body = self.request("POST", "/api/sites/example-client/settings", {"clarity_project_id": "projBBBB"})
        self.assertEqual(status, 200)
        status, body = self.request("GET", "/api/settings?site=tomlowndes")
        self.assertEqual(json.loads(body)["clarity_project_id"], "projAAAA")
        status, body = self.request("GET", "/api/settings?site=example-client")
        self.assertEqual(json.loads(body)["clarity_project_id"], "projBBBB")

        for path in (
            "/api/settings?site=../etc",
            "/api/settings?site=TomLowndes",
            "/api/sites/foo.bar/settings",
            "/api/sites/NOTVALID/settings",
        ):
            status, body = self.request("GET", path)
            self.assertEqual(status, 400, path + " " + body.decode())
        status, body = self.request("GET", "/api/settings?site=missing-site")
        self.assertEqual(status, 404)
        status, body = self.request("GET", "/api/sites/missing-site/status")
        self.assertEqual(status, 404)

        status, body = self.request("GET", "/api/reports")
        names = [row["name"] for row in json.loads(body)["reports"]]
        self.assertIn("monthly-report-2026-12-20-seo.pdf", names)
        status, body = self.request("GET", "/api/sites/example-client/reports")
        self.assertEqual(json.loads(body)["reports"], [])
        status, _ = self.request("GET", "/api/sites/example-client/reports/monthly-report-2026-12-20-seo.pdf")
        self.assertEqual(status, 404)

        status, body = self.request("DELETE", "/api/sites/tomlowndes")
        self.assertEqual(status, 400)
        status, body = self.request("DELETE", "/api/sites/example-client")
        self.assertEqual(status, 200, body.decode())
        self.assertIsNone(store.get_site("example-client"))

    def test_generate_does_not_leak_default_webhook(self):
        self.request("POST", "/api/sites", {"name": "Other Site", "slug": "other-site"})
        stub = _N8nStub()
        try:
            os.environ["N8N_PDF_WEBHOOK_URL"] = stub.url
            os.environ["N8N_PDF_WEBHOOK_SECRET"] = "default-hook-secret"
            status, body = self.request("POST", "/api/sites/other-site/reports/generate", {})
            self.assertEqual(status, 503, body.decode())
            self.assertEqual(stub.calls, [])
            status, body = self.request("POST", "/api/reports/generate", {})
            self.assertEqual(status, 202, body.decode())
            self.assertEqual(len(stub.calls), 1)
            self.assertEqual(stub.calls[0]["headers"].get("x-seo-board-token"), "default-hook-secret")
        finally:
            stub.close()
            os.environ.pop("N8N_PDF_WEBHOOK_URL", None)
            os.environ.pop("N8N_PDF_WEBHOOK_SECRET", None)
            self.request("DELETE", "/api/sites/other-site")

    def test_oauth_connect_and_callback_bind_site(self):
        self.request("POST", "/api/sites", {"name": "Client Two", "slug": "client-two"})
        self.request("POST", "/api/sites/client-two/settings", {
            "google_client_id": "client.apps.googleusercontent.com",
            "google_client_secret": "client-secret-zz",
        })
        conn = HTTPConnection("127.0.0.1", self.port, timeout=8)
        conn.request("GET", "/api/sites/client-two/google/connect")
        res = conn.getresponse()
        location = res.getheader("Location")
        res.read()
        conn.close()
        self.assertEqual(res.status, 302)
        self.assertIn("client.apps.googleusercontent.com", location)
        states = store.read_json(google_api.states_path(), {})
        self.assertTrue(states)
        state = next(iter(states))
        self.assertEqual(states[state]["site"], "client-two")

        def fake_form(url, fields):
            return 200, {"access_token": "tok-two", "refresh_token": "ref-two", "expires_in": 3600}

        with mock.patch.object(google_api, "_form", side_effect=fake_form), mock.patch.object(google_api, "fetch_email", return_value="two@example.test"):
            conn = HTTPConnection("127.0.0.1", self.port, timeout=8)
            conn.request("GET", "/api/google/callback?state=" + state + "&code=abc")
            res = conn.getresponse()
            location = res.getheader("Location")
            res.read()
            conn.close()
        self.assertEqual(res.status, 302)
        self.assertIn("site=client-two", location)
        self.assertIn("google=connected", location)
        self.assertEqual(store.load_settings("client-two")["google_refresh_token"], "ref-two")
        self.assertFalse((store.load_settings("tomlowndes").get("google_refresh_token") or "").strip())
        self.request("DELETE", "/api/sites/client-two")


if __name__ == "__main__":
    unittest.main()
