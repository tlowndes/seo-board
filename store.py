"""Server-side settings and small JSON files. Secrets never leave this process in full."""
import json
import os
import re
import stat
import threading
from datetime import datetime, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
_lock = threading.RLock()

WIDGET_TYPES = (
    "status",
    "search_kpis",
    "traffic_kpis",
    "clarity_summary",
    "search_queries",
    "search_pages",
    "search_chart",
    "trend_chart",
    "ranking_bands",
    "traffic_channels",
    "traffic_pages",
    "traffic_chart",
    "device_split",
    "clarity_pages",
    "quick_links",
    "notes",
    "ahrefs",
)
WIDGET_SIZES = ("half", "full")
MAX_WIDGETS = 20
MAX_NOTE_LEN = 4000
WIDGET_ID_RE = re.compile(r"^[a-z0-9_-]{1,40}$")
DEFAULT_WIDGETS = (
    {"id": "status", "type": "status", "size": "full"},
    {"id": "search_kpis", "type": "search_kpis", "size": "full"},
    {"id": "traffic_kpis", "type": "traffic_kpis", "size": "half"},
    {"id": "device_split", "type": "device_split", "size": "half"},
    {"id": "trend_chart", "type": "trend_chart", "size": "full"},
    {"id": "ranking_bands", "type": "ranking_bands", "size": "half"},
    {"id": "traffic_channels", "type": "traffic_channels", "size": "half"},
    {"id": "search_queries", "type": "search_queries", "size": "full"},
    {"id": "search_pages", "type": "search_pages", "size": "half"},
    {"id": "traffic_pages", "type": "traffic_pages", "size": "half"},
    {"id": "clarity_summary", "type": "clarity_summary", "size": "full"},
    {"id": "ahrefs", "type": "ahrefs", "size": "full"},
    {"id": "quick_links", "type": "quick_links", "size": "full"},
)

SECRET_KEYS = (
    "ahrefs_key",
    "google_client_secret",
    "google_refresh_token",
    "google_access_token",
    "clarity_token",
)


def data_dir():
    return os.environ.get("SEO_BOARD_DATA", os.path.join(HERE, "data"))


def shares_dir():
    return os.environ.get("SHARES_DIR", os.path.join(HERE, "shares"))


def reports_dir():
    return os.environ.get("REPORTS_DIR", "/reports")


REPORT_NAME_RE = re.compile(r"^[A-Za-z0-9._-]+\.pdf$")
MONTHLY_REPORT_RE = re.compile(
    r"^monthly-report-(\d{4}-\d{2}-\d{2})-(combined|seo|social-media|google-business-profile)\.pdf$"
)
DATE_IN_NAME_RE = re.compile(r"(\d{4}-\d{2}-\d{2})")
MONTHLY_KIND_ORDER = {
    "combined": 0,
    "seo": 1,
    "social-media": 2,
    "google-business-profile": 3,
}
MONTHLY_KIND_LABELS = {
    "combined": "Combined report",
    "seo": "SEO",
    "social-media": "Social media",
    "google-business-profile": "Google Business Profile",
}


def _inside_dir(path, root):
    try:
        resolved = os.path.realpath(path)
        base = os.path.realpath(root)
    except OSError:
        return False
    return resolved == base or resolved.startswith(base + os.sep)


def valid_report_name(filename):
    if not isinstance(filename, str) or not filename:
        return False
    if "\x00" in filename or "/" in filename or "\\" in filename or ".." in filename:
        return False
    if filename.startswith("."):
        return False
    return bool(REPORT_NAME_RE.fullmatch(filename))


def _parse_iso_date(value):
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except (TypeError, ValueError):
        return None
    return value


def _report_meta(name, st):
    monthly = MONTHLY_REPORT_RE.fullmatch(name)
    group_date = None
    kind = "other"
    label = name
    is_monthly_pack = False
    if monthly:
        parsed = _parse_iso_date(monthly.group(1))
        if parsed:
            group_date = parsed
            kind = monthly.group(2)
            label = MONTHLY_KIND_LABELS[kind]
            is_monthly_pack = True
    if not group_date:
        found = DATE_IN_NAME_RE.search(name)
        if found:
            group_date = _parse_iso_date(found.group(1))
    modified = datetime.fromtimestamp(st.st_mtime, timezone.utc).replace(microsecond=0)
    return {
        "name": name,
        "label": label,
        "group_date": group_date,
        "kind": kind,
        "size_bytes": int(st.st_size),
        "modified_at": modified.isoformat().replace("+00:00", "Z"),
        "is_monthly_pack": is_monthly_pack,
    }


def _report_sort(items):
    items = sorted(items, key=lambda row: row["name"])
    items = sorted(items, key=lambda row: row.get("modified_at") or "", reverse=True)
    items = sorted(
        items,
        key=lambda row: MONTHLY_KIND_ORDER.get(row.get("kind"), 99) if row.get("is_monthly_pack") else 99,
    )
    items = sorted(items, key=lambda row: 0 if row.get("is_monthly_pack") else 1)
    items = sorted(items, key=lambda row: row.get("group_date") or "", reverse=True)
    return items


def list_reports(reports_path=None):
    """Return metadata for regular PDF files in the reports folder. Never raises."""
    root = reports_path if reports_path is not None else reports_dir()
    if not root:
        return []
    try:
        real_root = os.path.realpath(root)
        entries = list(os.scandir(root))
    except OSError:
        return []
    found = []
    for entry in entries:
        name = entry.name
        if not valid_report_name(name):
            continue
        try:
            if entry.is_dir(follow_symlinks=False):
                continue
            if entry.is_symlink():
                resolved = os.path.realpath(entry.path)
                if not _inside_dir(resolved, real_root) or not os.path.isfile(resolved):
                    continue
                st = os.stat(resolved)
            else:
                if not entry.is_file(follow_symlinks=False):
                    continue
                resolved = os.path.realpath(entry.path)
                if not _inside_dir(resolved, real_root):
                    continue
                st = entry.stat(follow_symlinks=False)
            if not stat.S_ISREG(st.st_mode):
                continue
        except OSError:
            continue
        found.append(_report_meta(name, st))
    return _report_sort(found)


def resolve_report_file(filename, reports_path=None):
    """Return the real path of a PDF inside reports_dir, or None if missing.

    Raises ValueError when the filename is not a safe basename.
    """
    if not valid_report_name(filename):
        raise ValueError("That report name is not valid.")
    root = reports_path if reports_path is not None else reports_dir()
    if not root:
        return None
    try:
        real_root = os.path.realpath(root)
        candidate = os.path.join(root, filename)
        resolved = os.path.realpath(candidate)
    except OSError:
        return None
    if not _inside_dir(resolved, real_root) or resolved == real_root:
        return None
    try:
        if not os.path.isfile(resolved):
            return None
        st = os.stat(resolved)
    except OSError:
        return None
    if not stat.S_ISREG(st.st_mode):
        return None
    return resolved


def reports_payload(reports_path=None):
    reports = list_reports(reports_path)
    packs_map = {}
    other = []
    for item in reports:
        if item.get("is_monthly_pack") and item.get("group_date"):
            packs_map.setdefault(item["group_date"], []).append(item)
        else:
            other.append(item)
    packs = []
    for date in sorted(packs_map, reverse=True):
        files = sorted(packs_map[date], key=lambda row: MONTHLY_KIND_ORDER.get(row.get("kind"), 99))
        packs.append({"date": date, "reports": files})
    configured = bool((os.environ.get("N8N_PDF_WEBHOOK_URL") or "").strip())
    return {
        "reports": reports,
        "packs": packs,
        "other_reports": other,
        "generate_configured": configured,
    }


def settings_path():
    return os.path.join(data_dir(), "settings.json")


def dashboard_path():
    return os.path.join(data_dir(), "dashboard.json")


def _ensure_data():
    os.makedirs(data_dir(), exist_ok=True)


def atomic_write(path, obj, mode=0o600):
    _ensure_data()
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, mode)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(obj, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def read_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {} if default is None else default


def load_settings():
    with _lock:
        data = read_json(settings_path(), {})
        return data if isinstance(data, dict) else {}


def save_settings(updates):
    """Merge updates into settings.json. Empty secret values are ignored."""
    with _lock:
        current = load_settings()
        for key, value in updates.items():
            if key in SECRET_KEYS and (value is None or str(value).strip() == ""):
                continue
            if value is None:
                current.pop(key, None)
            else:
                current[key] = value
        atomic_write(settings_path(), current, 0o600)
        return current


def clear_keys(*keys):
    with _lock:
        current = load_settings()
        for key in keys:
            current.pop(key, None)
        atomic_write(settings_path(), current, 0o600)
        return current


def hint(value):
    text = (value or "").strip()
    return text[-4:] if text else None


def ahrefs_key():
    return (load_settings().get("ahrefs_key") or os.environ.get("AHREFS_API_KEY", "")).strip()


def public_settings(redirect_uri=None):
    s = load_settings()
    ahrefs = ahrefs_key()
    secret = (s.get("google_client_secret") or "").strip()
    clarity = (s.get("clarity_token") or "").strip()
    refresh = (s.get("google_refresh_token") or "").strip()
    out = {
        "ahrefs_key_set": bool(ahrefs),
        "ahrefs_key_hint": hint(ahrefs),
        "google_client_id": (s.get("google_client_id") or "").strip() or None,
        "google_client_id_set": bool((s.get("google_client_id") or "").strip()),
        "google_client_secret_set": bool(secret),
        "google_client_secret_hint": hint(secret),
        "google_connected": bool(refresh),
        "google_email": (s.get("google_email") or "").strip() or None,
        "ga4_property_id": (s.get("ga4_property_id") or "").strip() or None,
        "gsc_site_url": (s.get("gsc_site_url") or "").strip() or None,
        "clarity_token_set": bool(clarity),
        "clarity_token_hint": hint(clarity),
        "clarity_project_id": (s.get("clarity_project_id") or "").strip() or None,
        "clarity_connected": bool(clarity),
    }
    if redirect_uri:
        out["google_redirect_uri"] = redirect_uri
    return out


def source_status():
    s = public_settings()
    google_ready = s["google_connected"]
    return {
        "google": {
            "connected": google_ready,
            "email": s["google_email"],
            "ga4_ready": bool(google_ready and s["ga4_property_id"]),
            "gsc_ready": bool(google_ready and s["gsc_site_url"]),
            "ga4_property_id": s["ga4_property_id"],
            "gsc_site_url": s["gsc_site_url"],
        },
        "clarity": {
            "connected": s["clarity_connected"],
            "project_id": s["clarity_project_id"],
        },
        "ahrefs": {"connected": s["ahrefs_key_set"], "optional": True},
    }


def default_dashboard():
    return {"widgets": [dict(item) for item in DEFAULT_WIDGETS]}


def _clean_note(value):
    if value is None:
        return ""
    if not isinstance(value, str):
        raise ValueError("Notes must be plain text.")
    text = value.replace("\x00", "")
    if len(text) > MAX_NOTE_LEN:
        raise ValueError("Notes can be at most %d characters." % MAX_NOTE_LEN)
    return text


def validate_dashboard(payload, ignore_unknown=False):
    """Return a cleaned layout or raise ValueError."""
    if not isinstance(payload, dict):
        raise ValueError("Send a dashboard layout object.")
    widgets = payload.get("widgets")
    if not isinstance(widgets, list):
        raise ValueError("Layout must include a widgets list.")
    if len(widgets) > MAX_WIDGETS:
        raise ValueError("A dashboard can have at most %d widgets." % MAX_WIDGETS)
    cleaned = []
    seen_ids = set()
    seen_types = set()
    for item in widgets:
        if not isinstance(item, dict):
            if ignore_unknown:
                continue
            raise ValueError("Each widget must be an object.")
        widget_id = str(item.get("id") or "").strip()
        widget_type = str(item.get("type") or "").strip()
        size = str(item.get("size") or "").strip()
        if widget_type not in WIDGET_TYPES:
            if ignore_unknown:
                continue
            raise ValueError("Unknown widget type.")
        if not WIDGET_ID_RE.match(widget_id):
            if ignore_unknown:
                continue
            raise ValueError("Each widget needs a short id.")
        if widget_id in seen_ids or widget_type in seen_types:
            if ignore_unknown:
                continue
            raise ValueError("Widget ids must be unique." if widget_id in seen_ids else "Each widget type can appear only once.")
        if size not in WIDGET_SIZES:
            if ignore_unknown:
                continue
            raise ValueError("Widget size must be half or full.")
        seen_ids.add(widget_id)
        seen_types.add(widget_type)
        out = {"id": widget_id, "type": widget_type, "size": size}
        if widget_type == "notes":
            try:
                out["text"] = _clean_note(item.get("text"))
            except ValueError:
                if ignore_unknown:
                    out["text"] = ""
                else:
                    raise
        cleaned.append(out)
    return {"widgets": cleaned}


def load_dashboard():
    with _lock:
        raw = read_json(dashboard_path(), None)
        if raw is None:
            return default_dashboard()
        try:
            cleaned = validate_dashboard(raw, ignore_unknown=True)
        except ValueError:
            return default_dashboard()
        if not cleaned["widgets"]:
            return default_dashboard()
        return cleaned


def save_dashboard(payload):
    cleaned = validate_dashboard(payload)
    with _lock:
        atomic_write(dashboard_path(), cleaned, 0o600)
        return cleaned
