"""Google OAuth 2.0 plus GA4 and Search Console reads. Standard library only."""
import hashlib
import json
import os
import re
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime, timedelta, timezone

import store

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
GA4_REPORT = "https://analyticsdata.googleapis.com/v1beta/properties/{pid}:runReport"
GA4_ACCOUNTS = "https://analyticsadmin.googleapis.com/v1beta/accountSummaries"
GSC_SITES = "https://www.googleapis.com/webmasters/v3/sites"
GSC_QUERY = "https://www.googleapis.com/webmasters/v3/sites/{site}/searchAnalytics/query"

SCOPES = (
    "openid",
    "email",
    "https://www.googleapis.com/auth/analytics.readonly",
    "https://www.googleapis.com/auth/webmasters.readonly",
)
RANGES = {"7d": 7, "28d": 28, "90d": 90}
STATE_TTL = 10 * 60
CACHE_TTL = 20 * 60
GA4_ID_RE = re.compile(r"^(?:properties/)?(\d{5,20})$")
GSC_SITE_RE = re.compile(
    r"^(?:sc-domain:[a-z0-9][a-z0-9.-]*[a-z0-9]|https?://[^\s]+)$",
    re.I,
)

# Tests can replace this.
urlopen = urllib.request.urlopen


class ApiError(Exception):
    def __init__(self, status, message, connected=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.connected = connected


def states_path():
    return os.path.join(store.data_dir(), "oauth_states.json")


def _slug(site_slug=None):
    return store.resolve_site(site_slug) if site_slug else store.default_site()


def cache_dir(site_slug=None):
    return store.cache_dir(_slug(site_slug))


def normalise_ga4_property(value):
    text = str(value or "").strip()
    if not text:
        return ""
    if text.upper().startswith("G-"):
        raise ValueError("Use the numeric GA4 property ID, not the G- measurement ID.")
    m = GA4_ID_RE.match(text)
    if not m:
        raise ValueError("Enter a GA4 property ID such as 442284862 or properties/442284862.")
    return m.group(1)


def normalise_gsc_site(value):
    text = str(value or "").strip()
    if not text:
        return ""
    if text.lower().startswith("sc-domain:"):
        domain = text.split(":", 1)[1].strip().lower().rstrip(".")
        if not domain or " " in domain:
            raise ValueError("Enter a Search Console site such as sc-domain:example.co.uk.")
        return "sc-domain:" + domain
    if re.match(r"^https?://", text, re.I):
        parsed = urllib.parse.urlparse(text)
        if not parsed.netloc:
            raise ValueError("Enter a Search Console site URL.")
        path = parsed.path or "/"
        if not path.endswith("/"):
            path += "/"
        return urllib.parse.urlunparse((parsed.scheme.lower(), parsed.netloc.lower(), path, "", "", ""))
    if re.match(r"^[a-z0-9][a-z0-9.-]*\.[a-z]{2,}$", text, re.I):
        return "sc-domain:" + text.lower()
    raise ValueError("Enter a Search Console site such as sc-domain:example.co.uk.")


def parse_range(raw):
    key = (raw or "28d").strip().lower()
    if key not in RANGES:
        raise ApiError(400, "Choose a date range of 7d, 28d or 90d.")
    return key


def date_window(range_key, lag_days):
    days = RANGES[range_key]
    end = date.today() - timedelta(days=lag_days)
    start = end - timedelta(days=days - 1)
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=days - 1)
    return start, end, prev_start, prev_end


def _http(method, url, headers=None, body=None, timeout=25):
    data = None
    hdrs = dict(headers or {})
    if body is not None:
        if isinstance(body, (dict, list)):
            data = json.dumps(body).encode()
            hdrs.setdefault("Content-Type", "application/json")
        elif isinstance(body, str):
            data = body.encode()
        else:
            data = body
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        raw = e.read().decode() if e.fp else ""
        try:
            payload = json.loads(raw) if raw else {}
        except ValueError:
            payload = {"error": {"message": raw[:200]}}
        return e.code, payload
    except Exception as e:
        raise ApiError(502, "Could not reach Google. Try again shortly.") from e


def _form(url, fields):
    body = urllib.parse.urlencode(fields)
    return _http(
        "POST",
        url,
        headers={"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
        body=body,
    )


def _state_expiry(value):
    if isinstance(value, dict):
        try:
            return float(value.get("exp") or 0)
        except (TypeError, ValueError):
            return 0
    if isinstance(value, (int, float)):
        return float(value)
    return 0


def _state_site(value):
    if isinstance(value, dict):
        slug = str(value.get("site") or "").strip()
        if store.valid_slug(slug) and store.get_site(slug):
            return slug
        return None
    if isinstance(value, (int, float)):
        return store.default_site()
    return None


def _clean_states(states, now):
    cleaned = {}
    if not isinstance(states, dict):
        return cleaned
    for key, value in states.items():
        if _state_expiry(value) > now:
            cleaned[key] = value
    return cleaned


def new_oauth_state(site_slug=None):
    slug = _slug(site_slug)
    state = secrets.token_urlsafe(24)
    now = time.time()
    states = _clean_states(store.read_json(states_path(), {}), now)
    states[state] = {"site": slug, "exp": now + STATE_TTL}
    store.atomic_write(states_path(), states, 0o600)
    return state


def consume_oauth_state(state):
    if not state or not isinstance(state, str):
        return False
    now = time.time()
    states = store.read_json(states_path(), {})
    entry = states.pop(state, None) if isinstance(states, dict) else None
    cleaned = _clean_states(states, now)
    store.atomic_write(states_path(), cleaned, 0o600)
    if _state_expiry(entry) <= now:
        return False
    return _state_site(entry) or False


def google_configured(site_slug=None):
    s = store.load_settings(_slug(site_slug))
    return bool((s.get("google_client_id") or "").strip() and (s.get("google_client_secret") or "").strip())


def google_connected(site_slug=None):
    return bool((store.load_settings(_slug(site_slug)).get("google_refresh_token") or "").strip())


def auth_url(redirect_uri, state, site_slug=None):
    s = store.load_settings(_slug(site_slug))
    client_id = (s.get("google_client_id") or "").strip()
    if not client_id or not (s.get("google_client_secret") or "").strip():
        raise ApiError(503, "Save a Google OAuth client ID and secret in Settings first.", connected=False)
    q = {
        "client_id": client_id,
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(q)


def _save_tokens(payload, keep_refresh=True, site_slug=None):
    updates = {}
    access = payload.get("access_token")
    if access:
        updates["google_access_token"] = access
        expires = int(payload.get("expires_in") or 3600)
        updates["google_token_expiry"] = int(time.time()) + max(60, expires)
    refresh = payload.get("refresh_token")
    if refresh:
        updates["google_refresh_token"] = refresh
    elif not keep_refresh:
        pass
    if updates:
        store.save_settings(updates, _slug(site_slug))


def exchange_code(code, redirect_uri, site_slug=None):
    slug = _slug(site_slug)
    s = store.load_settings(slug)
    status, payload = _form(
        TOKEN_URL,
        {
            "code": code,
            "client_id": (s.get("google_client_id") or "").strip(),
            "client_secret": (s.get("google_client_secret") or "").strip(),
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        },
    )
    if status != 200 or not payload.get("access_token"):
        raise ApiError(502, "Google did not return an access token. Check the client ID, secret and redirect URI.")
    if not payload.get("refresh_token") and not (s.get("google_refresh_token") or "").strip():
        raise ApiError(502, "Google did not return a refresh token. Disconnect, then connect again and allow access.")
    _save_tokens(payload, site_slug=slug)
    email = fetch_email(payload["access_token"])
    if email:
        store.save_settings({"google_email": email}, slug)
    return True


def fetch_email(access_token):
    status, payload = _http(
        "GET",
        USERINFO_URL,
        headers={"Authorization": "Bearer " + access_token, "Accept": "application/json"},
    )
    if status == 200:
        return (payload.get("email") or "").strip() or None
    return None


def refresh_access_token(site_slug=None):
    slug = _slug(site_slug)
    s = store.load_settings(slug)
    refresh = (s.get("google_refresh_token") or "").strip()
    if not refresh:
        raise ApiError(503, "Google is not connected. Open Settings to connect.", connected=False)
    status, payload = _form(
        TOKEN_URL,
        {
            "client_id": (s.get("google_client_id") or "").strip(),
            "client_secret": (s.get("google_client_secret") or "").strip(),
            "refresh_token": refresh,
            "grant_type": "refresh_token",
        },
    )
    if status != 200 or not payload.get("access_token"):
        err = ""
        if isinstance(payload.get("error"), str):
            err = payload.get("error")
        if err in ("invalid_grant", "unauthorized_client"):
            store.clear_keys(
                "google_refresh_token", "google_access_token", "google_token_expiry", "google_email",
                site_slug=slug,
            )
            raise ApiError(503, "Google access was revoked or expired. Connect again in Settings.", connected=False)
        raise ApiError(502, "Could not refresh the Google access token. Try connecting again in Settings.")
    _save_tokens(payload, site_slug=slug)
    return payload["access_token"]


def access_token(site_slug=None):
    slug = _slug(site_slug)
    s = store.load_settings(slug)
    token = (s.get("google_access_token") or "").strip()
    expiry = int(s.get("google_token_expiry") or 0)
    if token and expiry > time.time() + 60:
        return token
    return refresh_access_token(slug)


def disconnect(site_slug=None):
    slug = _slug(site_slug)
    s = store.load_settings(slug)
    token = (s.get("google_refresh_token") or s.get("google_access_token") or "").strip()
    if token:
        try:
            _form(REVOKE_URL, {"token": token})
        except ApiError:
            pass
    store.clear_keys(
        "google_refresh_token", "google_access_token", "google_token_expiry", "google_email",
        site_slug=slug,
    )
    _wipe_google_cache(slug)


def _wipe_google_cache(site_slug=None):
    folder = cache_dir(site_slug)
    if not os.path.isdir(folder):
        return
    for name in os.listdir(folder):
        if name.startswith("ga4_") or name.startswith("gsc_"):
            try:
                os.remove(os.path.join(folder, name))
            except OSError:
                pass


def google_get(url, site_slug=None):
    slug = _slug(site_slug)
    token = access_token(slug)
    status, payload = _http("GET", url, headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
    if status == 401:
        token = refresh_access_token(slug)
        status, payload = _http("GET", url, headers={"Authorization": "Bearer " + token, "Accept": "application/json"})
    return status, payload


def google_post(url, body, site_slug=None):
    slug = _slug(site_slug)
    token = access_token(slug)
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json"}
    status, payload = _http("POST", url, headers=headers, body=body)
    if status == 401:
        token = refresh_access_token(slug)
        headers["Authorization"] = "Bearer " + token
        status, payload = _http("POST", url, headers=headers, body=body)
    return status, payload


def _google_error(status, payload, fallback):
    msg = fallback
    err = payload.get("error") if isinstance(payload, dict) else None
    if isinstance(err, dict) and err.get("message"):
        msg = str(err["message"])
    elif isinstance(err, str):
        msg = err
    if status in (401, 403):
        raise ApiError(503, "Google refused access. Reconnect in Settings and check the property permissions.", connected=False)
    if status == 404:
        raise ApiError(400, "That Google property or site was not found. Check the ID in Settings.")
    raise ApiError(502, msg)


def list_ga4_properties(site_slug=None):
    slug = _slug(site_slug)
    if not google_connected(slug):
        raise ApiError(503, "Google is not connected.", connected=False)
    props = []
    page = None
    for _ in range(10):
        url = GA4_ACCOUNTS + "?pageSize=200"
        if page:
            url += "&pageToken=" + urllib.parse.quote(page)
        status, payload = google_get(url, slug)
        if status != 200:
            _google_error(status, payload, "Could not list GA4 properties.")
        for account in payload.get("accountSummaries") or []:
            account_name = account.get("displayName") or ""
            for p in account.get("propertySummaries") or []:
                raw = p.get("property") or ""
                try:
                    pid = normalise_ga4_property(raw)
                except ValueError:
                    continue
                props.append({
                    "id": pid,
                    "name": p.get("displayName") or pid,
                    "account": account_name,
                })
        page = payload.get("nextPageToken")
        if not page:
            break
    return props


def list_gsc_sites(site_slug=None):
    slug = _slug(site_slug)
    if not google_connected(slug):
        raise ApiError(503, "Google is not connected.", connected=False)
    status, payload = google_get(GSC_SITES, slug)
    if status != 200:
        _google_error(status, payload, "Could not list Search Console sites.")
    sites = []
    for entry in payload.get("siteEntry") or []:
        url = (entry.get("siteUrl") or "").strip()
        if url:
            sites.append({"url": url, "permission": entry.get("permissionLevel") or ""})
    return sites


def parse_ga4_rows(payload):
    dims = [h.get("name") for h in payload.get("dimensionHeaders") or []]
    mets = [h.get("name") for h in payload.get("metricHeaders") or []]
    rows = []
    for row in payload.get("rows") or []:
        item = {}
        for i, d in enumerate(row.get("dimensionValues") or []):
            if i < len(dims):
                item[dims[i]] = d.get("value")
        for i, m in enumerate(row.get("metricValues") or []):
            if i < len(mets):
                item[mets[i]] = _num(m.get("value"))
        rows.append(item)
    totals = {}
    metric_totals = payload.get("totals") or []
    if metric_totals:
        values = metric_totals[0].get("metricValues") or []
        for i, m in enumerate(values):
            if i < len(mets):
                totals[mets[i]] = _num(m.get("value"))
    elif len(rows) == 1 and not dims:
        totals = {k: rows[0].get(k) for k in mets}
    return rows, totals


def parse_gsc_rows(payload):
    rows = []
    for row in payload.get("rows") or []:
        keys = row.get("keys") or []
        rows.append({
            "keys": keys,
            "clicks": _num(row.get("clicks")) or 0,
            "impressions": _num(row.get("impressions")) or 0,
            "ctr": _num(row.get("ctr")),
            "position": _num(row.get("position")),
        })
    return rows


def _num(value):
    if value is None or value == "":
        return None
    try:
        n = float(value)
    except (TypeError, ValueError):
        return None
    if n.is_integer():
        return int(n)
    return n


LOW_CTR_IMPRESSIONS = 20
LOW_CTR_PERCENT = 2.0
POSITION_BANDS = (
    ("1-3", "Pos 1–3", 0, 3),
    ("4-10", "Pos 4–10", 3, 10),
    ("11-20", "Pos 11–20", 10, 20),
    ("21+", "Pos 21+", 20, None),
)


def pct_change(current, previous):
    if current is None or previous is None:
        return None
    try:
        prev = float(previous)
        cur = float(current)
    except (TypeError, ValueError):
        return None
    if prev == 0:
        return None
    return round(((cur - prev) / prev) * 1000) / 10


def ctr_as_percent(ctr):
    if ctr is None or ctr == "":
        return None
    try:
        value = float(ctr)
    except (TypeError, ValueError):
        return None
    return value * 100 if value <= 1 else value


def is_low_ctr(impressions, ctr):
    """Flag rows with meaningful impressions and CTR under 2%.

    Board payloads store CTR as a percentage, so 1.8 means 1.8%.
    """
    try:
        impr = float(impressions or 0)
        percent = None if ctr is None or ctr == "" else float(ctr)
    except (TypeError, ValueError):
        return False
    return impr >= LOW_CTR_IMPRESSIONS and percent is not None and percent < LOW_CTR_PERCENT


def position_bands(rows):
    counts = {key: 0 for key, _label, _lo, _hi in POSITION_BANDS}
    for row in rows or []:
        pos = row.get("position")
        if pos is None:
            continue
        try:
            value = float(pos)
        except (TypeError, ValueError):
            continue
        if value <= 3:
            counts["1-3"] += 1
        elif value <= 10:
            counts["4-10"] += 1
        elif value <= 20:
            counts["11-20"] += 1
        else:
            counts["21+"] += 1
    return [
        {"id": key, "label": label, "queries": counts[key]}
        for key, label, _lo, _hi in POSITION_BANDS
    ]


def normalise_device(name):
    text = str(name or "").strip().lower()
    if "mobile" in text:
        return "Mobile"
    if "tablet" in text:
        return "Tablet"
    if "desktop" in text:
        return "Desktop"
    return str(name or "Unknown").strip() or "Unknown"


def kpi_deltas(current, previous, keys):
    current = current or {}
    previous = previous or {}
    return {key: pct_change(current.get(key), previous.get(key)) for key in keys}


def _cache_key(prefix, *parts, site_slug=None):
    raw = "|".join(str(p) for p in parts)
    digest = hashlib.sha256(raw.encode()).hexdigest()[:16]
    safe = re.sub(r"[^a-zA-Z0-9._-]+", "_", str(parts[0]))[:40]
    return os.path.join(cache_dir(site_slug), f"{prefix}_{safe}_{digest}.json")


def _cache_get(path):
    data = store.read_json(path, None)
    if not isinstance(data, dict):
        return None
    if time.time() - float(data.get("saved_at") or 0) > CACHE_TTL:
        return None
    return data.get("payload")


def _cache_put(path, payload):
    store.atomic_write(path, {"saved_at": time.time(), "payload": payload}, 0o600)


def _ga4_report(pid, body, site_slug=None):
    status, payload = google_post(GA4_REPORT.format(pid=pid), body, site_slug)
    if status != 200:
        _google_error(status, payload, "GA4 could not run that report. Check the property ID.")
    return payload


def _gsc_query(site, body, site_slug=None):
    url = GSC_QUERY.format(site=urllib.parse.quote(site, safe=""))
    status, payload = google_post(url, body, site_slug)
    if status != 200:
        _google_error(status, payload, "Search Console could not run that query. Check the site URL.")
    return payload


def ga4_dashboard(range_key, site_slug=None):
    slug = _slug(site_slug)
    s = store.load_settings(slug)
    if not google_connected(slug):
        raise ApiError(200, "Google Analytics is not connected.", connected=False)
    try:
        pid = normalise_ga4_property(s.get("ga4_property_id"))
    except ValueError as e:
        raise ApiError(400, str(e))
    if not pid:
        raise ApiError(200, "Choose a GA4 property in Settings.", connected=False)
    cache_path = _cache_key("ga4v2", pid, range_key, site_slug=slug)
    cached = _cache_get(cache_path)
    if cached:
        cached = dict(cached)
        cached["cached"] = True
        return cached

    start, end, prev_start, prev_end = date_window(range_key, lag_days=1)
    metrics = [
        {"name": "activeUsers"},
        {"name": "sessions"},
        {"name": "screenPageViews"},
        {"name": "engagementRate"},
        {"name": "userEngagementDuration"},
    ]
    current = _ga4_report(pid, {
        "dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
        "metrics": metrics,
        "metricAggregations": ["TOTAL"],
    }, slug)
    previous = _ga4_report(pid, {
        "dateRanges": [{"startDate": prev_start.isoformat(), "endDate": prev_end.isoformat()}],
        "metrics": metrics,
        "metricAggregations": ["TOTAL"],
    }, slug)
    daily = _ga4_report(pid, {
        "dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
        "dimensions": [{"name": "date"}],
        "metrics": [{"name": "sessions"}, {"name": "activeUsers"}, {"name": "screenPageViews"}],
        "orderBys": [{"dimension": {"dimensionName": "date"}}],
        "limit": 100,
    }, slug)
    pages = _ga4_report(pid, {
        "dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
        "dimensions": [{"name": "pagePath"}, {"name": "pageTitle"}],
        "metrics": [{"name": "screenPageViews"}, {"name": "activeUsers"}, {"name": "sessions"}],
        "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}],
        "limit": 15,
    }, slug)
    channels = _ga4_report(pid, {
        "dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
        "dimensions": [{"name": "sessionDefaultChannelGroup"}],
        "metrics": [{"name": "sessions"}, {"name": "engagementRate"}, {"name": "activeUsers"}],
        "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}],
        "limit": 12,
    }, slug)
    sources = _ga4_report(pid, {
        "dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
        "dimensions": [{"name": "sessionSourceMedium"}],
        "metrics": [{"name": "sessions"}, {"name": "activeUsers"}],
        "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}],
        "limit": 12,
    }, slug)
    previous_daily = None
    previous_pages = None
    devices = None
    try:
        previous_daily = _ga4_report(pid, {
            "dateRanges": [{"startDate": prev_start.isoformat(), "endDate": prev_end.isoformat()}],
            "dimensions": [{"name": "date"}],
            "metrics": [{"name": "sessions"}, {"name": "activeUsers"}, {"name": "screenPageViews"}],
            "orderBys": [{"dimension": {"dimensionName": "date"}}],
            "limit": 100,
        }, slug)
    except ApiError:
        previous_daily = None
    try:
        previous_pages = _ga4_report(pid, {
            "dateRanges": [{"startDate": prev_start.isoformat(), "endDate": prev_end.isoformat()}],
            "dimensions": [{"name": "pagePath"}, {"name": "pageTitle"}],
            "metrics": [{"name": "screenPageViews"}, {"name": "activeUsers"}, {"name": "sessions"}],
            "orderBys": [{"metric": {"metricName": "screenPageViews"}, "desc": True}],
            "limit": 15,
        }, slug)
    except ApiError:
        previous_pages = None
    try:
        devices = _ga4_report(pid, {
            "dateRanges": [{"startDate": start.isoformat(), "endDate": end.isoformat()}],
            "dimensions": [{"name": "deviceCategory"}],
            "metrics": [{"name": "sessions"}, {"name": "activeUsers"}],
            "orderBys": [{"metric": {"metricName": "sessions"}, "desc": True}],
            "limit": 8,
        }, slug)
    except ApiError:
        devices = None

    _, cur = parse_ga4_rows(current)
    _, prev = parse_ga4_rows(previous)
    daily_rows, _ = parse_ga4_rows(daily)
    page_rows, _ = parse_ga4_rows(pages)
    channel_rows, _ = parse_ga4_rows(channels)
    source_rows, _ = parse_ga4_rows(sources)
    prev_daily_rows, _ = parse_ga4_rows(previous_daily) if previous_daily else ([], {})
    prev_page_rows, _ = parse_ga4_rows(previous_pages) if previous_pages else ([], {})
    device_rows, _ = parse_ga4_rows(devices) if devices else ([], {})

    def kpi(block):
        users = block.get("activeUsers") or 0
        duration = block.get("userEngagementDuration") or 0
        rate = block.get("engagementRate")
        return {
            "active_users": users,
            "sessions": block.get("sessions") or 0,
            "views": block.get("screenPageViews") or 0,
            "engagement_rate": None if rate is None else round(float(rate) * 1000) / 10,
            "avg_engagement_seconds": round(float(duration) / float(users), 1) if users else None,
        }

    out = {
        "connected": True,
        "cached": False,
        "property_id": pid,
        "range": range_key,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "prev_start": prev_start.isoformat(),
        "prev_end": prev_end.isoformat(),
        "kpis": kpi(cur),
        "previous": kpi(prev),
        "deltas": kpi_deltas(kpi(cur), kpi(prev), ("active_users", "sessions", "views", "engagement_rate")),
        "daily": [
            {
                "date": _ga4_date(r.get("date")),
                "sessions": r.get("sessions") or 0,
                "active_users": r.get("activeUsers") or 0,
                "views": r.get("screenPageViews") or 0,
            }
            for r in daily_rows
        ],
        "previous_daily": [
            {
                "date": _ga4_date(r.get("date")),
                "sessions": r.get("sessions") or 0,
                "active_users": r.get("activeUsers") or 0,
                "views": r.get("screenPageViews") or 0,
            }
            for r in prev_daily_rows
        ],
        "pages": [
            {
                "path": r.get("pagePath") or "",
                "title": r.get("pageTitle") or "",
                "views": r.get("screenPageViews") or 0,
                "users": r.get("activeUsers") or 0,
                "sessions": r.get("sessions") or 0,
            }
            for r in page_rows
        ],
        "previous_pages": [
            {
                "path": r.get("pagePath") or "",
                "title": r.get("pageTitle") or "",
                "views": r.get("screenPageViews") or 0,
                "users": r.get("activeUsers") or 0,
                "sessions": r.get("sessions") or 0,
            }
            for r in prev_page_rows
        ],
        "devices": [
            {
                "device": normalise_device(r.get("deviceCategory")),
                "sessions": r.get("sessions") or 0,
                "users": r.get("activeUsers") or 0,
            }
            for r in device_rows
        ],
        "channels": [
            {
                "channel": r.get("sessionDefaultChannelGroup") or "",
                "sessions": r.get("sessions") or 0,
                "users": r.get("activeUsers") or 0,
                "engagement_rate": None if r.get("engagementRate") is None else round(float(r["engagementRate"]) * 1000) / 10,
            }
            for r in channel_rows
        ],
        "sources": [
            {
                "source_medium": r.get("sessionSourceMedium") or "",
                "sessions": r.get("sessions") or 0,
                "users": r.get("activeUsers") or 0,
            }
            for r in source_rows
        ],
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }
    _cache_put(cache_path, out)
    return out


def _ga4_date(value):
    text = str(value or "")
    if re.fullmatch(r"\d{8}", text):
        return f"{text[:4]}-{text[4:6]}-{text[6:]}"
    return text


def gsc_dashboard(range_key, site_slug=None):
    slug = _slug(site_slug)
    s = store.load_settings(slug)
    if not google_connected(slug):
        raise ApiError(200, "Search Console is not connected.", connected=False)
    site = (s.get("gsc_site_url") or "").strip()
    if not site:
        raise ApiError(200, "Choose a Search Console site in Settings.", connected=False)
    cache_path = _cache_key("gscv2", site, range_key, site_slug=slug)
    cached = _cache_get(cache_path)
    if cached:
        cached = dict(cached)
        cached["cached"] = True
        return cached

    start, end, prev_start, prev_end = date_window(range_key, lag_days=2)
    current = parse_gsc_rows(_gsc_query(site, {"startDate": start.isoformat(), "endDate": end.isoformat()}, slug))
    previous = parse_gsc_rows(_gsc_query(site, {"startDate": prev_start.isoformat(), "endDate": prev_end.isoformat()}, slug))
    daily = parse_gsc_rows(_gsc_query(site, {
        "startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": ["date"], "rowLimit": 100,
    }, slug))
    queries = parse_gsc_rows(_gsc_query(site, {
        "startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": ["query"], "rowLimit": 15,
    }, slug))
    pages = parse_gsc_rows(_gsc_query(site, {
        "startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": ["page"], "rowLimit": 15,
    }, slug))
    previous_daily = []
    previous_queries = []
    previous_pages = []
    band_queries = queries
    devices = []
    try:
        previous_daily = parse_gsc_rows(_gsc_query(site, {
            "startDate": prev_start.isoformat(), "endDate": prev_end.isoformat(), "dimensions": ["date"], "rowLimit": 100,
        }, slug))
    except ApiError:
        previous_daily = []
    try:
        previous_queries = parse_gsc_rows(_gsc_query(site, {
            "startDate": prev_start.isoformat(), "endDate": prev_end.isoformat(), "dimensions": ["query"], "rowLimit": 15,
        }, slug))
    except ApiError:
        previous_queries = []
    try:
        previous_pages = parse_gsc_rows(_gsc_query(site, {
            "startDate": prev_start.isoformat(), "endDate": prev_end.isoformat(), "dimensions": ["page"], "rowLimit": 15,
        }, slug))
    except ApiError:
        previous_pages = []
    try:
        band_queries = parse_gsc_rows(_gsc_query(site, {
            "startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": ["query"], "rowLimit": 250,
        }, slug))
    except ApiError:
        band_queries = queries
    try:
        devices = parse_gsc_rows(_gsc_query(site, {
            "startDate": start.isoformat(), "endDate": end.isoformat(), "dimensions": ["device"], "rowLimit": 8,
        }, slug))
    except ApiError:
        devices = []

    def kpi(rows):
        if not rows:
            return {"clicks": 0, "impressions": 0, "ctr": None, "position": None}
        row = rows[0]
        ctr = row.get("ctr")
        return {
            "clicks": row.get("clicks") or 0,
            "impressions": row.get("impressions") or 0,
            "ctr": None if ctr is None else round(float(ctr) * 1000) / 10,
            "position": None if row.get("position") is None else round(float(row["position"]) * 10) / 10,
        }

    daily_sorted = sorted(daily, key=lambda r: (r.get("keys") or [""])[0])
    previous_daily_sorted = sorted(previous_daily, key=lambda r: (r.get("keys") or [""])[0])

    def gsc_daily_row(r):
        return {
            "date": (r.get("keys") or [""])[0],
            "clicks": r.get("clicks") or 0,
            "impressions": r.get("impressions") or 0,
            "ctr": None if r.get("ctr") is None else round(float(r["ctr"]) * 1000) / 10,
            "position": None if r.get("position") is None else round(float(r["position"]) * 10) / 10,
        }

    def gsc_query_row(r):
        ctr = None if r.get("ctr") is None else round(float(r["ctr"]) * 1000) / 10
        impressions = r.get("impressions") or 0
        return {
            "query": (r.get("keys") or [""])[0],
            "clicks": r.get("clicks") or 0,
            "impressions": impressions,
            "ctr": ctr,
            "position": None if r.get("position") is None else round(float(r["position"]) * 10) / 10,
            "low_ctr": is_low_ctr(impressions, ctr),
        }

    def gsc_page_row(r):
        ctr = None if r.get("ctr") is None else round(float(r["ctr"]) * 1000) / 10
        impressions = r.get("impressions") or 0
        return {
            "page": (r.get("keys") or [""])[0],
            "clicks": r.get("clicks") or 0,
            "impressions": impressions,
            "ctr": ctr,
            "position": None if r.get("position") is None else round(float(r["position"]) * 10) / 10,
            "low_ctr": is_low_ctr(impressions, ctr),
        }

    band_rows = [
        {
            "query": (r.get("keys") or [""])[0],
            "position": None if r.get("position") is None else round(float(r["position"]) * 10) / 10,
        }
        for r in band_queries
    ]
    current_kpis = kpi(current)
    previous_kpis = kpi(previous)
    out = {
        "connected": True,
        "cached": False,
        "site_url": site,
        "range": range_key,
        "start": start.isoformat(),
        "end": end.isoformat(),
        "prev_start": prev_start.isoformat(),
        "prev_end": prev_end.isoformat(),
        "kpis": current_kpis,
        "previous": previous_kpis,
        "deltas": kpi_deltas(current_kpis, previous_kpis, ("clicks", "impressions", "ctr", "position")),
        "daily": [gsc_daily_row(r) for r in daily_sorted],
        "previous_daily": [gsc_daily_row(r) for r in previous_daily_sorted],
        "queries": [gsc_query_row(r) for r in queries],
        "previous_queries": [gsc_query_row(r) for r in previous_queries],
        "pages": [gsc_page_row(r) for r in pages],
        "previous_pages": [gsc_page_row(r) for r in previous_pages],
        "position_bands": position_bands(band_rows),
        "devices": [
            {
                "device": normalise_device((r.get("keys") or [""])[0]),
                "clicks": r.get("clicks") or 0,
                "impressions": r.get("impressions") or 0,
                "ctr": None if r.get("ctr") is None else round(float(r["ctr"]) * 1000) / 10,
                "position": None if r.get("position") is None else round(float(r["position"]) * 10) / 10,
            }
            for r in devices
        ],
        "low_ctr_rule": {
            "impressions_min": LOW_CTR_IMPRESSIONS,
            "ctr_below_percent": LOW_CTR_PERCENT,
        },
        "fetched_at": datetime.now(timezone.utc).isoformat(),
    }
    _cache_put(cache_path, out)
    return out
