"""Lightweight tests for settings redaction, OAuth helpers, parsers, Clarity cache and share links."""
import json
import os
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

# Import after tests set env in setUp via reload pattern.
import clarity_api
import google_api
import server
import store


class BoardTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "data")
        self.shares = os.path.join(self.tmp.name, "shares")
        os.makedirs(self.data)
        os.makedirs(self.shares)
        os.environ["SEO_BOARD_DATA"] = self.data
        os.environ["SHARES_DIR"] = self.shares
        os.environ.pop("AHREFS_API_KEY", None)
        os.environ.pop("SEO_BOARD_BASE_URL", None)
        server.cache.clear()

    def tearDown(self):
        self.tmp.cleanup()

    def test_settings_redaction(self):
        store.save_settings({
            "ahrefs_key": "ahrefs-secret-key-1234",
            "google_client_id": "abc.apps.googleusercontent.com",
            "google_client_secret": "google-secret-xyz9",
            "google_refresh_token": "refresh-token-value",
            "google_access_token": "access-token-value",
            "clarity_token": "clarity-token-9876",
            "clarity_project_id": "proj1234",
            "ga4_property_id": "442284862",
        })
        public = store.public_settings("https://seo.tomlowndes.co.uk/api/google/callback")
        dumped = json.dumps(public)
        self.assertNotIn("ahrefs-secret-key-1234", dumped)
        self.assertNotIn("google-secret-xyz9", dumped)
        self.assertNotIn("refresh-token-value", dumped)
        self.assertNotIn("access-token-value", dumped)
        self.assertNotIn("clarity-token-9876", dumped)
        self.assertTrue(public["ahrefs_key_set"])
        self.assertEqual(public["ahrefs_key_hint"], "1234")
        self.assertEqual(public["google_client_secret_hint"], "xyz9")
        self.assertEqual(public["clarity_token_hint"], "9876")
        self.assertTrue(public["google_connected"])
        self.assertEqual(oct(os.stat(store.settings_path()).st_mode & 0o777), "0o600")

    def test_save_settings_keeps_existing_secrets(self):
        store.save_settings({"ahrefs_key": "ahrefs-secret-key-1234", "clarity_token": "clarity-token-9876"})
        store.save_settings({"clarity_project_id": "proj1234", "ahrefs_key": ""})
        s = store.load_settings()
        self.assertEqual(s["ahrefs_key"], "ahrefs-secret-key-1234")
        self.assertEqual(s["clarity_token"], "clarity-token-9876")
        self.assertEqual(s["clarity_project_id"], "proj1234")

    def test_ga4_and_gsc_normalise(self):
        self.assertEqual(google_api.normalise_ga4_property("442284862"), "442284862")
        self.assertEqual(google_api.normalise_ga4_property("properties/442284862"), "442284862")
        with self.assertRaises(ValueError):
            google_api.normalise_ga4_property("G-ABCDEF")
        self.assertEqual(google_api.normalise_gsc_site("sc-domain:TomLowndes.co.uk"), "sc-domain:tomlowndes.co.uk")
        self.assertEqual(google_api.normalise_gsc_site("tomlowndes.co.uk"), "sc-domain:tomlowndes.co.uk")
        self.assertEqual(google_api.normalise_gsc_site("https://www.example.co.uk"), "https://www.example.co.uk/")

    def test_oauth_state_single_use_and_expiry(self):
        state = google_api.new_oauth_state()
        self.assertTrue(google_api.consume_oauth_state(state))
        self.assertFalse(google_api.consume_oauth_state(state))
        expired = "expired-state"
        store.atomic_write(google_api.states_path(), {expired: time.time() - 5}, 0o600)
        self.assertFalse(google_api.consume_oauth_state(expired))
        self.assertFalse(google_api.consume_oauth_state("missing"))

    def test_parse_ga4_and_gsc(self):
        rows, totals = google_api.parse_ga4_rows({
            "metricHeaders": [{"name": "sessions"}, {"name": "activeUsers"}],
            "totals": [{"metricValues": [{"value": "12"}, {"value": "9"}]}],
            "rows": [],
        })
        self.assertEqual(totals["sessions"], 12)
        self.assertEqual(totals["activeUsers"], 9)
        daily, _ = google_api.parse_ga4_rows({
            "dimensionHeaders": [{"name": "date"}],
            "metricHeaders": [{"name": "sessions"}],
            "rows": [{"dimensionValues": [{"value": "20261201"}], "metricValues": [{"value": "4"}]}],
        })
        self.assertEqual(daily[0]["date"], "20261201")
        self.assertEqual(google_api._ga4_date("20261201"), "2026-12-01")
        gsc = google_api.parse_gsc_rows({
            "rows": [{"keys": ["bakery near me"], "clicks": 4, "impressions": 40, "ctr": 0.1, "position": 3.2}]
        })
        self.assertEqual(gsc[0]["keys"][0], "bakery near me")
        self.assertEqual(gsc[0]["clicks"], 4)

    def test_clarity_parse_cache_and_quota(self):
        store.save_settings({"clarity_token": "clarity-token-9876", "clarity_project_id": "proj1234"})
        payload = [
            {"metricName": "Traffic", "information": [{
                "totalSessionCount": "10", "totalBotSessionCount": "2", "distinctUserCount": "7",
                "pagesPerSessionPercentage": 1.5,
            }]},
            {"metricName": "ScrollDepth", "information": [{"averageScrollDepth": 64}]},
            {"metricName": "RageClickCount", "information": [{
                "sessionsCount": "10", "sessionsWithMetricPercentage": 5, "subTotal": "1",
            }]},
            {"metricName": "DeadClickCount", "information": [{
                "sessionsCount": "10", "sessionsWithMetricPercentage": 8, "subTotal": "2",
            }]},
            {"metricName": "QuickbackClick", "information": [{
                "sessionsCount": "10", "sessionsWithMetricPercentage": 1, "subTotal": "1",
            }]},
            {"metricName": "ExcessiveScroll", "information": [{
                "sessionsCount": "10", "sessionsWithMetricPercentage": 0, "subTotal": "0",
            }]},
        ]
        parsed = clarity_api.parse_clarity(payload)
        self.assertEqual(parsed["metrics"]["sessions"], 10)
        self.assertEqual(parsed["metrics"]["human_sessions"], 8)
        self.assertEqual(parsed["metrics"]["scroll_depth"], 64)
        self.assertEqual(parsed["metrics"]["rage_clicks"]["percent"], 5)

        calls = {"n": 0}

        def fake_fetch(token, days, dimension=None):
            calls["n"] += 1
            if dimension == "URL":
                return [{
                    "metricName": "Traffic",
                    "information": [{
                        "totalSessionCount": "4", "totalBotSessionCount": "0",
                        "distinctUserCount": "3", "Url": "https://example.co.uk/",
                    }],
                }]
            return payload

        with mock.patch.object(clarity_api, "_fetch", side_effect=fake_fetch):
            first = clarity_api.dashboard(days=3)
            second = clarity_api.dashboard(days=3)
        self.assertEqual(calls["n"], 2)
        self.assertFalse(first["cached"])
        self.assertTrue(second["cached"])
        self.assertEqual(second["pages"][0]["url"], "https://example.co.uk/")
        self.assertTrue(os.path.exists(clarity_api.cache_path()))

        # Cap at 10 requests per UTC day. Cache is ignored on force, so further calls must stop.
        store.atomic_write(clarity_api.quota_path(), {"date": clarity_api._today(), "count": 10}, 0o600)
        with mock.patch.object(clarity_api, "_fetch", side_effect=fake_fetch):
            cached = clarity_api.dashboard(days=3, force=True)
        self.assertTrue(cached["cached"])
        self.assertEqual(calls["n"], 2)
        os.remove(clarity_api.cache_path())
        with mock.patch.object(clarity_api, "_fetch", side_effect=fake_fetch):
            with self.assertRaises(clarity_api.ClarityError) as ctx:
                clarity_api.dashboard(days=3, force=True)
        self.assertEqual(ctx.exception.status, 429)
        self.assertEqual(calls["n"], 2)


class ShareAndHttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = os.path.join(cls.tmp.name, "data")
        cls.shares = os.path.join(cls.tmp.name, "shares")
        os.makedirs(cls.data)
        os.makedirs(cls.shares)
        os.environ["SEO_BOARD_DATA"] = cls.data
        os.environ["SHARES_DIR"] = cls.shares
        token = "a" * 24
        html_name = token + ".html"
        with open(os.path.join(cls.shares, html_name), "w", encoding="utf-8") as f:
            f.write("<html><body>shared report</body></html>")
        expires = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        with open(os.path.join(cls.shares, "shares.json"), "w", encoding="utf-8") as f:
            json.dump({token: {"file": html_name, "expires": expires, "label": "Client"}}, f)
        cls.token = token
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def get(self, path):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", path)
        res = conn.getresponse()
        body = res.read()
        headers = {k.lower(): v for k, v in res.getheaders()}
        conn.close()
        return res.status, headers, body

    def post(self, path, obj):
        raw = json.dumps(obj).encode()
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("POST", path, body=raw, headers={"Content-Type": "application/json", "Content-Length": str(len(raw))})
        res = conn.getresponse()
        body = res.read()
        conn.close()
        return res.status, body

    def test_share_route(self):
        status, headers, body = self.get("/s/" + self.token)
        self.assertEqual(status, 200)
        self.assertIn(b"shared report", body)
        self.assertEqual(headers.get("cache-control"), "no-store")
        self.assertIn("noindex", headers.get("x-robots-tag", ""))
        status, _, body = self.get("/s/short")
        self.assertEqual(status, 404)
        status, _, body = self.get("/s/" + "b" * 24)
        self.assertEqual(status, 404)
        self.assertIn(b"expired or been revoked", body)

    def test_settings_http_redacts_and_pages_exist(self):
        status, body = self.post("/api/settings", {
            "google_client_id": "demo.apps.googleusercontent.com",
            "google_client_secret": "super-secret-value",
            "ga4_property_id": "properties/442284862",
            "gsc_site_url": "sc-domain:example.co.uk",
        })
        self.assertEqual(status, 200, body.decode())
        data = json.loads(body)
        dumped = json.dumps(data)
        self.assertNotIn("super-secret-value", dumped)
        self.assertEqual(data["ga4_property_id"], "442284862")
        status, body = self.post("/api/settings", {"clarity_token": "clarity-token-9876", "clarity_project_id": "proj1234"})
        self.assertEqual(status, 200, body.decode())
        self.assertNotIn("clarity-token-9876", body.decode())
        store.clear_keys("clarity_token")
        self.assertTrue(data["google_redirect_uri"].endswith("/api/google/callback"))
        for path in ("/", "/index.html", "/traffic.html", "/search.html", "/reports.html", "/clarity.html", "/settings.html", "/tools.html"):
            status, headers, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertIn(b"noindex,nofollow", body)
        status, _, body = self.get("/api/ga4?range=28d")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        self.assertFalse(payload["connected"])
        self.assertNotIn("super-secret-value", body.decode())
        status, _, body = self.get("/api/clarity?days=3")
        self.assertEqual(status, 200)
        self.assertFalse(json.loads(body)["connected"])


class DashboardLayoutTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.data = os.path.join(self.tmp.name, "data")
        os.makedirs(self.data)
        os.environ["SEO_BOARD_DATA"] = self.data
        os.environ["SHARES_DIR"] = os.path.join(self.tmp.name, "shares")
        os.makedirs(os.environ["SHARES_DIR"])

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_layout_when_missing(self):
        layout = store.load_dashboard()
        types = [w["type"] for w in layout["widgets"]]
        self.assertEqual(types, [w["type"] for w in store.DEFAULT_WIDGETS])
        self.assertTrue(all(w["size"] in store.WIDGET_SIZES for w in layout["widgets"]))
        self.assertFalse(os.path.exists(store.dashboard_path()))

    def test_valid_save_and_load(self):
        payload = {
            "widgets": [
                {"id": "status", "type": "status", "size": "full"},
                {"id": "search_kpis", "type": "search_kpis", "size": "half"},
                {"id": "notes", "type": "notes", "size": "full", "text": "Check titles on /pricing"},
            ]
        }
        saved = store.save_dashboard(payload)
        loaded = store.load_dashboard()
        self.assertEqual(saved, loaded)
        self.assertEqual(loaded["widgets"][2]["text"], "Check titles on /pricing")
        self.assertEqual(oct(os.stat(store.dashboard_path()).st_mode & 0o777), "0o600")

    def test_notes_persist_and_stay_plain_text(self):
        store.save_dashboard({
            "widgets": [{"id": "notes", "type": "notes", "size": "half", "text": "<script>alert(1)</script>\nKeep going"}]
        })
        loaded = store.load_dashboard()
        self.assertEqual(loaded["widgets"][0]["text"], "<script>alert(1)</script>\nKeep going")

    def test_invalid_type_size_and_duplicates_rejected(self):
        with self.assertRaises(ValueError):
            store.save_dashboard({"widgets": [{"id": "x", "type": "made_up", "size": "full"}]})
        with self.assertRaises(ValueError):
            store.save_dashboard({"widgets": [{"id": "status", "type": "status", "size": "wide"}]})
        with self.assertRaises(ValueError):
            store.save_dashboard({"widgets": [
                {"id": "a", "type": "status", "size": "full"},
                {"id": "b", "type": "status", "size": "half"},
            ]})
        with self.assertRaises(ValueError):
            store.save_dashboard({"widgets": [{"id": "notes", "type": "notes", "size": "full", "text": "x" * 4001}]})
        with self.assertRaises(ValueError):
            store.save_dashboard({"widgets": [{"id": "notes", "type": "notes", "size": "full", "text": ["nope"]}]})
        self.assertFalse(os.path.exists(store.dashboard_path()))

    def test_corrupt_file_falls_back_to_default(self):
        with open(store.dashboard_path(), "w", encoding="utf-8") as f:
            f.write("{not json")
        layout = store.load_dashboard()
        self.assertEqual([w["type"] for w in layout["widgets"]], [w["type"] for w in store.DEFAULT_WIDGETS])
        store.atomic_write(store.dashboard_path(), {"widgets": [{"id": "bad", "type": "hack", "size": "full"}]}, 0o600)
        layout = store.load_dashboard()
        self.assertEqual(layout, store.default_dashboard())

    def test_unknown_widgets_are_ignored_and_valid_ones_kept(self):
        store.atomic_write(store.dashboard_path(), {
            "widgets": [
                {"id": "status", "type": "status", "size": "full"},
                {"id": "legacy", "type": "old_widget", "size": "full"},
                {"id": "trend_chart", "type": "trend_chart", "size": "full"},
                {"id": "notes", "type": "notes", "size": "half", "text": "Keep me"},
            ]
        }, 0o600)
        layout = store.load_dashboard()
        self.assertEqual([w["type"] for w in layout["widgets"]], ["status", "trend_chart", "notes"])
        self.assertEqual(layout["widgets"][2]["text"], "Keep me")

    def test_older_saved_layout_still_loads(self):
        store.save_dashboard({
            "widgets": [
                {"id": "status", "type": "status", "size": "full"},
                {"id": "search_chart", "type": "search_chart", "size": "half"},
                {"id": "traffic_chart", "type": "traffic_chart", "size": "half"},
            ]
        })
        layout = store.load_dashboard()
        self.assertEqual([w["type"] for w in layout["widgets"]], ["status", "search_chart", "traffic_chart"])


class ChartAggregationTest(unittest.TestCase):
    def test_position_bands(self):
        bands = google_api.position_bands([
            {"position": 1.2},
            {"position": 3},
            {"position": 4.0},
            {"position": 10},
            {"position": 11.4},
            {"position": 20},
            {"position": 21},
            {"position": None},
        ])
        self.assertEqual([b["queries"] for b in bands], [2, 2, 2, 1])
        self.assertEqual(bands[2]["label"], "Pos 11–20")

    def test_previous_period_deltas(self):
        self.assertEqual(google_api.pct_change(120, 100), 20.0)
        self.assertEqual(google_api.pct_change(80, 100), -20.0)
        self.assertIsNone(google_api.pct_change(10, 0))
        self.assertIsNone(google_api.pct_change(10, None))
        deltas = google_api.kpi_deltas(
            {"clicks": 50, "impressions": 200, "ctr": 4.0, "position": 8.0},
            {"clicks": 40, "impressions": 250, "ctr": 5.0, "position": 10.0},
            ("clicks", "impressions", "ctr", "position"),
        )
        self.assertEqual(deltas["clicks"], 25.0)
        self.assertEqual(deltas["impressions"], -20.0)
        self.assertEqual(deltas["ctr"], -20.0)
        self.assertEqual(deltas["position"], -20.0)

    def test_device_split_normalise(self):
        self.assertEqual(google_api.normalise_device("MOBILE"), "Mobile")
        self.assertEqual(google_api.normalise_device("desktop"), "Desktop")
        self.assertEqual(google_api.normalise_device("Tablet"), "Tablet")
        self.assertEqual(google_api.normalise_device("smart tv"), "smart tv")

    def test_low_ctr_flagging(self):
        self.assertTrue(google_api.is_low_ctr(20, 1.9))
        self.assertTrue(google_api.is_low_ctr(80, 0.4))
        self.assertFalse(google_api.is_low_ctr(19, 0.4))
        self.assertFalse(google_api.is_low_ctr(40, 2.0))
        self.assertFalse(google_api.is_low_ctr(40, None))

    def test_clarity_js_errors_and_zero_sessions(self):
        parsed = clarity_api.parse_clarity([
            {"metricName": "Traffic", "information": [{
                "totalSessionCount": "0", "totalBotSessionCount": "0", "distinctUserCount": "0",
            }]},
            {"metricName": "ScrollDepth", "information": [{"averageScrollDepth": 0}]},
            {"metricName": "ScriptErrorCount", "information": [{
                "sessionsCount": "0", "sessionsWithMetricPercentage": 0, "subTotal": "0",
            }]},
            {"metricName": "RageClickCount", "information": [{
                "sessionsCount": "0", "sessionsWithMetricPercentage": 0, "subTotal": "0",
            }]},
        ])
        self.assertEqual(parsed["metrics"]["sessions"], 0)
        self.assertTrue(parsed["metrics"]["zero_sessions"])
        self.assertEqual(parsed["metrics"]["js_errors"]["percent"], 0)
        self.assertEqual(parsed["metrics"]["scroll_depth"], 0)


class DashboardHttpTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.data = os.path.join(cls.tmp.name, "data")
        cls.shares = os.path.join(cls.tmp.name, "shares")
        os.makedirs(cls.data)
        os.makedirs(cls.shares)
        os.environ["SEO_BOARD_DATA"] = cls.data
        os.environ["SHARES_DIR"] = cls.shares
        token = "c" * 24
        html_name = token + ".html"
        with open(os.path.join(cls.shares, html_name), "w", encoding="utf-8") as f:
            f.write("<html><body>shared report</body></html>")
        expires = (datetime.now(timezone.utc) + timedelta(days=2)).isoformat()
        with open(os.path.join(cls.shares, "shares.json"), "w", encoding="utf-8") as f:
            json.dump({token: {"file": html_name, "expires": expires, "label": "Client"}}, f)
        cls.token = token
        store.save_settings({"ahrefs_key": "ahrefs-secret-key-1234", "clarity_token": "clarity-token-9876"})
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        cls.port = cls.httpd.server_address[1]
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.tmp.cleanup()

    def get(self, path):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", path)
        res = conn.getresponse()
        body = res.read()
        conn.close()
        return res.status, body

    def put(self, path, obj, raw=None, content_type="application/json"):
        payload = raw if raw is not None else json.dumps(obj).encode()
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("PUT", path, body=payload, headers={"Content-Type": content_type, "Content-Length": str(len(payload))})
        res = conn.getresponse()
        body = res.read()
        conn.close()
        return res.status, body

    def test_http_default_save_load_and_notes(self):
        status, body = self.get("/api/dashboard/layout")
        self.assertEqual(status, 200)
        layout = json.loads(body)
        self.assertEqual([w["type"] for w in layout["widgets"]], [w["type"] for w in store.DEFAULT_WIDGETS])
        dumped = body.decode()
        self.assertNotIn("ahrefs-secret-key-1234", dumped)
        self.assertNotIn("clarity-token-9876", dumped)

        status, body = self.put("/api/dashboard/layout", {
            "widgets": [
                {"id": "quick_links", "type": "quick_links", "size": "full"},
                {"id": "notes", "type": "notes", "size": "full", "text": "Refresh the homepage copy"},
            ]
        })
        self.assertEqual(status, 200, body.decode())
        saved = json.loads(body)
        self.assertEqual(saved["widgets"][1]["text"], "Refresh the homepage copy")
        status, body = self.get("/api/dashboard/layout")
        self.assertEqual(json.loads(body)["widgets"][1]["text"], "Refresh the homepage copy")

        status, _, share = self._share()
        self.assertEqual(status, 200)
        self.assertIn(b"shared report", share)

    def _share(self):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request("GET", "/s/" + self.token)
        res = conn.getresponse()
        body = res.read()
        conn.close()
        return res.status, {k.lower(): v for k, v in res.getheaders()}, body

    def test_http_rejects_invalid_and_oversize(self):
        status, body = self.put("/api/dashboard/layout", {
            "widgets": [{"id": "status", "type": "unknown", "size": "full"}]
        })
        self.assertEqual(status, 400)
        self.assertIn("Unknown widget type", body.decode())
        status, body = self.put("/api/dashboard/layout", {
            "widgets": [{"id": "status", "type": "status", "size": "wide"}]
        })
        self.assertEqual(status, 400)
        huge = json.dumps({"widgets": [{"id": "notes", "type": "notes", "size": "full", "text": "n" * 40000}]}).encode()
        status, body = self.put("/api/dashboard/layout", None, raw=huge)
        self.assertEqual(status, 400)
        self.assertIn("too large", body.decode())

    def test_http_corrupt_fallback(self):
        with open(store.dashboard_path(), "w", encoding="utf-8") as f:
            f.write("[]")
        status, body = self.get("/api/dashboard/layout")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(body), store.default_dashboard())
        status, page = self.get("/index.html")
        self.assertEqual(status, 200)
        self.assertIn(b"dashboard.js", page)
        self.assertIn(b"charts.js", page)
        self.assertIn(b"Customise", page)


PDF_BYTES = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF\n"


def write_pdf(folder, name, mtime=None):
    path = os.path.join(folder, name)
    with open(path, "wb") as f:
        f.write(PDF_BYTES)
    if mtime is not None:
        os.utime(path, (mtime, mtime))
    return path


class ReportsStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reports = os.path.join(self.tmp.name, "reports")
        self.data = os.path.join(self.tmp.name, "data")
        os.makedirs(self.reports)
        os.makedirs(self.data)
        os.environ["REPORTS_DIR"] = self.reports
        os.environ["SEO_BOARD_DATA"] = self.data
        os.environ.pop("N8N_PDF_WEBHOOK_URL", None)
        os.environ.pop("N8N_PDF_WEBHOOK_SECRET", None)

    def tearDown(self):
        self.tmp.cleanup()

    def test_lists_pdfs_groups_packs_and_ignores_other_files(self):
        write_pdf(self.reports, "monthly-report-2026-11-01-seo.pdf", 1_700_000_000)
        write_pdf(self.reports, "monthly-report-2026-12-20-google-business-profile.pdf", 1_710_000_100)
        write_pdf(self.reports, "monthly-report-2026-12-20-seo.pdf", 1_710_000_200)
        write_pdf(self.reports, "monthly-report-2026-12-20-combined.pdf", 1_710_000_050)
        write_pdf(self.reports, "monthly-report-2026-12-20-social-media.pdf", 1_710_000_150)
        write_pdf(self.reports, "seo-report-2026-12-20.pdf", 1_709_000_000)
        write_pdf(self.reports, "seo-report-2026-12-20-with-ahrefs.pdf", 1_709_500_000)
        write_pdf(self.reports, ".hidden.pdf")
        with open(os.path.join(self.reports, "notes.csv"), "w", encoding="utf-8") as f:
            f.write("query,clicks\n")
        os.makedirs(os.path.join(self.reports, "nested"))
        write_pdf(os.path.join(self.reports, "nested"), "monthly-report-2026-12-21-seo.pdf")

        reports = store.list_reports()
        names = [row["name"] for row in reports]
        self.assertEqual(names, [
            "monthly-report-2026-12-20-combined.pdf",
            "monthly-report-2026-12-20-seo.pdf",
            "monthly-report-2026-12-20-social-media.pdf",
            "monthly-report-2026-12-20-google-business-profile.pdf",
            "seo-report-2026-12-20-with-ahrefs.pdf",
            "seo-report-2026-12-20.pdf",
            "monthly-report-2026-11-01-seo.pdf",
        ])
        combined = reports[0]
        self.assertEqual(combined["label"], "Combined report")
        self.assertEqual(combined["kind"], "combined")
        self.assertEqual(combined["group_date"], "2026-12-20")
        self.assertTrue(combined["is_monthly_pack"])
        self.assertEqual(combined["size_bytes"], len(PDF_BYTES))
        self.assertTrue(combined["modified_at"].endswith("Z"))
        earlier = [row for row in reports if not row["is_monthly_pack"]]
        self.assertEqual([row["name"] for row in earlier], [
            "seo-report-2026-12-20-with-ahrefs.pdf",
            "seo-report-2026-12-20.pdf",
        ])
        self.assertNotIn("notes.csv", names)
        self.assertNotIn(".hidden.pdf", names)

        payload = store.reports_payload()
        self.assertEqual([pack["date"] for pack in payload["packs"]], ["2026-12-20", "2026-11-01"])
        self.assertEqual(
            [row["label"] for row in payload["packs"][0]["reports"]],
            ["Combined report", "SEO", "Social media", "Google Business Profile"],
        )
        self.assertEqual(len(payload["other_reports"]), 2)
        self.assertFalse(payload["generate_configured"])

    def test_missing_reports_dir_returns_empty(self):
        missing = os.path.join(self.tmp.name, "does-not-exist")
        os.environ["REPORTS_DIR"] = missing
        self.assertEqual(store.list_reports(), [])
        payload = store.reports_payload()
        self.assertEqual(payload["reports"], [])
        self.assertEqual(payload["packs"], [])
        self.assertEqual(payload["other_reports"], [])

    def test_rejects_path_traversal_symlinks_and_non_pdfs(self):
        write_pdf(self.reports, "monthly-report-2026-12-20-seo.pdf")
        outside = os.path.join(self.tmp.name, "outside.pdf")
        with open(outside, "wb") as f:
            f.write(PDF_BYTES)
        os.symlink(outside, os.path.join(self.reports, "escape.pdf"))
        os.symlink(os.path.join(self.reports, "monthly-report-2026-12-20-seo.pdf"), os.path.join(self.reports, "alias.pdf"))

        names = [row["name"] for row in store.list_reports()]
        self.assertIn("monthly-report-2026-12-20-seo.pdf", names)
        self.assertIn("alias.pdf", names)
        self.assertNotIn("escape.pdf", names)

        self.assertEqual(
            store.resolve_report_file("monthly-report-2026-12-20-seo.pdf"),
            os.path.realpath(os.path.join(self.reports, "monthly-report-2026-12-20-seo.pdf")),
        )
        self.assertIsNone(store.resolve_report_file("missing.pdf"))
        self.assertIsNone(store.resolve_report_file("escape.pdf"))
        for bad in (
            "../outside.pdf",
            "..\\outside.pdf",
            "nested/file.pdf",
            "notes.csv",
            "monthly-report-2026-12-20-seo.pdf.exe",
            ".hidden.pdf",
            "foo.pdf\x00.txt",
            "",
            "a" * 20,
        ):
            with self.assertRaises(ValueError):
                store.resolve_report_file(bad)


class _N8nStub:
    def __init__(self, status=200, delay=0):
        self.status = status
        self.delay = delay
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
                if parent.delay:
                    time.sleep(parent.delay)
                self.send_response(parent.status)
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


class ReportsHttpTest(unittest.TestCase):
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
        write_pdf(cls.reports, "monthly-report-2026-12-20-combined.pdf")
        write_pdf(cls.reports, "monthly-report-2026-12-20-seo.pdf")
        write_pdf(cls.reports, "seo-report-2026-12-20.pdf")
        with open(os.path.join(cls.reports, "export.csv"), "w", encoding="utf-8") as f:
            f.write("a,b\n")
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

    def get(self, path):
        conn = HTTPConnection("127.0.0.1", self.port, timeout=15)
        conn.request("GET", path)
        res = conn.getresponse()
        body = res.read()
        headers = {k.lower(): v for k, v in res.getheaders()}
        conn.close()
        return res.status, headers, body

    def post(self, path, obj=None):
        raw = json.dumps({} if obj is None else obj).encode()
        conn = HTTPConnection("127.0.0.1", self.port, timeout=15)
        conn.request("POST", path, body=raw, headers={"Content-Type": "application/json", "Content-Length": str(len(raw))})
        res = conn.getresponse()
        body = res.read()
        conn.close()
        return res.status, body

    def test_list_and_stream_pdf_headers(self):
        status, headers, body = self.get("/api/reports")
        self.assertEqual(status, 200)
        payload = json.loads(body)
        names = [row["name"] for row in payload["reports"]]
        self.assertIn("monthly-report-2026-12-20-combined.pdf", names)
        self.assertIn("seo-report-2026-12-20.pdf", names)
        self.assertNotIn("export.csv", names)
        self.assertEqual(payload["packs"][0]["date"], "2026-12-20")
        self.assertFalse(payload["generate_configured"])
        self.assertNotIn(self.reports, body.decode())

        status, headers, body = self.get("/api/reports/monthly-report-2026-12-20-seo.pdf")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("content-type"), "application/pdf")
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("content-disposition"), 'inline; filename="monthly-report-2026-12-20-seo.pdf"')
        self.assertTrue(body.startswith(b"%PDF"))

        status, headers, body = self.get("/api/reports/monthly-report-2026-12-20-seo.pdf?download=1")
        self.assertEqual(status, 200)
        self.assertEqual(headers.get("content-type"), "application/pdf")
        self.assertEqual(headers.get("x-content-type-options"), "nosniff")
        self.assertEqual(headers.get("content-disposition"), 'attachment; filename="monthly-report-2026-12-20-seo.pdf"')

        status, _, body = self.get("/api/reports/../server.py")
        self.assertEqual(status, 400)
        self.assertNotIn(b"/agent", body)
        self.assertNotIn(self.reports.encode(), body)
        status, _, body = self.get("/api/reports/%2e%2e%2fserver.py")
        self.assertEqual(status, 400)
        status, _, body = self.get("/api/reports/export.csv")
        self.assertEqual(status, 400)
        status, _, body = self.get("/api/reports/missing-report.pdf")
        self.assertEqual(status, 404)
        self.assertNotIn(self.reports.encode(), body)
        status, _, page = self.get("/reports.html")
        self.assertEqual(status, 200)
        self.assertIn(b"Generate PDF now", page)
        self.assertIn(b"reports.js", page)

    def test_generate_unconfigured_success_and_upstream_failure(self):
        os.environ.pop("N8N_PDF_WEBHOOK_URL", None)
        os.environ.pop("N8N_PDF_WEBHOOK_SECRET", None)
        status, body = self.post("/api/reports/generate")
        self.assertEqual(status, 503)
        self.assertEqual(json.loads(body)["error"], "PDF generation is not configured yet.")

        stub = _N8nStub(status=200)
        secret = "super-secret-webhook-token"
        try:
            os.environ["N8N_PDF_WEBHOOK_URL"] = stub.url
            os.environ["N8N_PDF_WEBHOOK_SECRET"] = secret
            status, body = self.post("/api/reports/generate")
            self.assertEqual(status, 202, body.decode())
            payload = json.loads(body)
            self.assertTrue(payload["ok"])
            self.assertEqual(payload["message"], "PDF run started. Checking for new reports…")
            self.assertNotIn(secret, body.decode())
            self.assertEqual(len(stub.calls), 1)
            self.assertEqual(stub.calls[0]["body"], b"{}")
            self.assertEqual(stub.calls[0]["headers"].get("content-type"), "application/json")
            self.assertEqual(stub.calls[0]["headers"].get("x-seo-board-token"), secret)
            listed = json.loads(self.get("/api/reports")[2])
            self.assertTrue(listed["generate_configured"])
        finally:
            stub.close()

        failing = _N8nStub(status=500)
        try:
            os.environ["N8N_PDF_WEBHOOK_URL"] = failing.url
            os.environ["N8N_PDF_WEBHOOK_SECRET"] = secret
            status, body = self.post("/api/reports/generate")
            self.assertEqual(status, 502)
            text = body.decode()
            self.assertNotIn(secret, text)
            self.assertNotIn(failing.url, text)
            self.assertNotIn("Traceback", text)
            self.assertIn("error", json.loads(body))
        finally:
            failing.close()
            os.environ.pop("N8N_PDF_WEBHOOK_URL", None)
            os.environ.pop("N8N_PDF_WEBHOOK_SECRET", None)

    def test_missing_reports_dir_is_graceful(self):
        previous = os.environ.get("REPORTS_DIR")
        os.environ["REPORTS_DIR"] = os.path.join(self.tmp.name, "missing-reports")
        try:
            status, _, body = self.get("/api/reports")
            self.assertEqual(status, 200)
            payload = json.loads(body)
            self.assertEqual(payload["reports"], [])
            self.assertEqual(payload["packs"], [])
            self.assertEqual(payload["other_reports"], [])
        finally:
            if previous is None:
                os.environ.pop("REPORTS_DIR", None)
            else:
                os.environ["REPORTS_DIR"] = previous


if __name__ == "__main__":
    unittest.main()
