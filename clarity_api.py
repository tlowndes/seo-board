"""Microsoft Clarity Data Export API with disk cache and a 10-request daily cap."""
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

import store

CLARITY_URL = "https://www.clarity.ms/export-data/api/v1/project-live-insights"
DAILY_LIMIT = 10
CACHE_TTL = 6 * 60 * 60
FRICTION = (
    "DeadClickCount",
    "RageClickCount",
    "QuickbackClick",
    "ExcessiveScroll",
    "ScriptErrorCount",
    "ErrorClickCount",
)

_lock = threading.RLock()
urlopen = urllib.request.urlopen


class ClarityError(Exception):
    def __init__(self, status, message, connected=None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.connected = connected


def _slug(site_slug=None):
    return store.resolve_site(site_slug) if site_slug else store.default_site()


def cache_path(site_slug=None):
    return store.clarity_cache_path(_slug(site_slug))


def quota_path(site_slug=None):
    return store.clarity_quota_path(_slug(site_slug))


def _today():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def quota_state(site_slug=None):
    data = store.read_json(quota_path(site_slug), {})
    today = _today()
    if data.get("date") != today:
        return {"date": today, "count": 0}
    return {"date": today, "count": int(data.get("count") or 0)}


def remaining(site_slug=None):
    return max(0, DAILY_LIMIT - quota_state(site_slug)["count"])


def _bump_quota(n=1, site_slug=None):
    state = quota_state(site_slug)
    state["count"] = int(state["count"]) + n
    store.atomic_write(quota_path(site_slug), state, 0o600)
    return state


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


def parse_clarity(payload):
    """Turn a Clarity export list into headline metrics and optional URL rows."""
    metrics = {}
    if not isinstance(payload, list):
        return {"metrics": {}, "pages": []}
    pages = {}
    for block in payload:
        if not isinstance(block, dict):
            continue
        name = block.get("metricName")
        rows = block.get("information") or []
        if not name or not isinstance(rows, list):
            continue
        metrics[name] = rows
        for row in rows:
            if not isinstance(row, dict):
                continue
            url = row.get("Url") or row.get("URL") or row.get("url")
            if not url:
                continue
            page = pages.setdefault(url, {"url": url})
            if name == "Traffic":
                sessions = _num(row.get("totalSessionCount")) or 0
                bots = _num(row.get("totalBotSessionCount")) or 0
                page["sessions"] = sessions
                page["bot_sessions"] = bots
                page["human_sessions"] = max(0, sessions - bots)
                page["users"] = _num(row.get("distinctUserCount") or row.get("distantUserCount"))
            elif name == "ScrollDepth":
                page["scroll_depth"] = _num(row.get("averageScrollDepth"))
            elif name in FRICTION:
                page[name] = {
                    "sessions": _num(row.get("sessionsCount")),
                    "percent": _num(row.get("sessionsWithMetricPercentage")),
                    "subtotal": _num(row.get("subTotal")),
                }
    summary = summarise(metrics)
    page_list = sorted(pages.values(), key=lambda p: p.get("sessions") or 0, reverse=True)[:15]
    return {"metrics": summary, "pages": page_list}


def _first(rows):
    if isinstance(rows, list) and rows and isinstance(rows[0], dict):
        return rows[0]
    return {}


def summarise(metrics):
    traffic = _first(metrics.get("Traffic"))
    scroll = _first(metrics.get("ScrollDepth"))
    sessions = _num(traffic.get("totalSessionCount")) or 0
    bots = _num(traffic.get("totalBotSessionCount")) or 0
    out = {
        "sessions": sessions,
        "bot_sessions": bots,
        "human_sessions": max(0, sessions - bots) if traffic else None,
        "users": _num(traffic.get("distinctUserCount") or traffic.get("distantUserCount")),
        "pages_per_session": _num(traffic.get("pagesPerSessionPercentage") or traffic.get("PagesPerSessionPercentage")),
        "scroll_depth": _num(scroll.get("averageScrollDepth")),
    }
    for name, key in (
        ("DeadClickCount", "dead_clicks"),
        ("RageClickCount", "rage_clicks"),
        ("QuickbackClick", "quickbacks"),
        ("ExcessiveScroll", "excessive_scroll"),
        ("ScriptErrorCount", "js_errors"),
        ("ErrorClickCount", "error_clicks"),
    ):
        row = _first(metrics.get(name))
        out[key] = {
            "percent": _num(row.get("sessionsWithMetricPercentage")),
            "subtotal": _num(row.get("subTotal")),
            "sessions": _num(row.get("sessionsCount")),
        } if row else None
    sessions_n = out.get("sessions") or 0
    out["zero_sessions"] = bool(traffic) and sessions_n == 0
    return out


def _fetch(token, days, dimension=None):
    params = {"numOfDays": str(days)}
    if dimension:
        params["dimension1"] = dimension
    url = CLARITY_URL + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(
        url,
        method="GET",
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urlopen(req, timeout=25) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        if e.code in (401, 403):
            raise ClarityError(503, "Clarity refused the token. Check the API token in Settings.", connected=False)
        if e.code == 429:
            raise ClarityError(429, "Clarity's daily limit of 10 requests has been reached. Cached data is shown if available.")
        raise ClarityError(502, "Clarity refused the request (HTTP %d)." % e.code)
    except ClarityError:
        raise
    except Exception as e:
        raise ClarityError(502, "Could not reach Microsoft Clarity. Try again later.") from e


def _read_cache(site_slug=None):
    data = store.read_json(cache_path(site_slug), None)
    return data if isinstance(data, dict) else None


def _cache_age(cache):
    try:
        return time.time() - float(cache.get("saved_at") or 0)
    except (TypeError, ValueError):
        return CACHE_TTL + 1


def dashboard(days=3, force=False, site_slug=None):
    slug = _slug(site_slug)
    days = int(days or 3)
    if days not in (1, 2, 3):
        raise ClarityError(400, "Clarity can only export the last 1, 2 or 3 days.")
    token = (store.load_settings(slug).get("clarity_token") or "").strip()
    project_id = (store.load_settings(slug).get("clarity_project_id") or "").strip()
    heatmaps = (
        "https://clarity.microsoft.com/projects/view/%s/heatmaps" % urllib.parse.quote(project_id)
        if project_id else None
    )
    quota = quota_state(slug)
    info = {
        "connected": bool(token),
        "project_id": project_id or None,
        "heatmaps_url": heatmaps,
        "days": days,
        "quota_limit": DAILY_LIMIT,
        "quota_used": quota["count"],
        "quota_remaining": max(0, DAILY_LIMIT - quota["count"]),
        "quota_date": quota["date"],
        "cache_ttl_hours": CACHE_TTL // 3600,
    }
    if not token:
        info.update({"connected": False, "message": "Microsoft Clarity is not connected."})
        return info

    with _lock:
        cache = _read_cache(slug)
        fresh = (
            cache
            and cache.get("days") == days
            and _cache_age(cache) < CACHE_TTL
            and cache.get("summary")
        )
        if cache and not force and (fresh or remaining(slug) < 2):
            return _from_cache(cache, info, stale=not fresh, site_slug=slug)
        if remaining(slug) < 2:
            if cache:
                return _from_cache(cache, info, stale=True, site_slug=slug)
            raise ClarityError(429, "Clarity's daily limit of 10 requests has been reached. Try again tomorrow.")

        summary_raw = _fetch(token, days)
        _bump_quota(1, slug)
        pages_raw = None
        if remaining(slug) >= 1:
            pages_raw = _fetch(token, days, "URL")
            _bump_quota(1, slug)
        parsed_summary = parse_clarity(summary_raw)
        parsed_pages = parse_clarity(pages_raw) if pages_raw is not None else {"pages": []}
        saved = {
            "saved_at": time.time(),
            "fetched_at": datetime.now(timezone.utc).isoformat(),
            "days": days,
            "summary": parsed_summary["metrics"],
            "pages": parsed_pages.get("pages") or [],
        }
        store.atomic_write(cache_path(slug), saved, 0o600)
        quota = quota_state(slug)
        info.update({
            "quota_used": quota["count"],
            "quota_remaining": max(0, DAILY_LIMIT - quota["count"]),
            "cached": False,
            "stale": False,
            "fetched_at": saved["fetched_at"],
            "summary": saved["summary"],
            "pages": saved["pages"],
        })
        return info


def _from_cache(cache, info, stale, site_slug=None):
    quota = quota_state(site_slug)
    info.update({
        "connected": True,
        "cached": True,
        "stale": stale,
        "fetched_at": cache.get("fetched_at"),
        "days": cache.get("days") or info["days"],
        "summary": cache.get("summary") or {},
        "pages": cache.get("pages") or [],
        "quota_used": quota["count"],
        "quota_remaining": max(0, DAILY_LIMIT - quota["count"]),
    })
    return info
