"""Server-side settings and small JSON files. Secrets never leave this process in full."""
import json
import os
import re
import shutil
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
    "n8n_pdf_webhook_secret",
)

DEFAULT_SITE_SLUG = "tomlowndes"
DEFAULT_SITE_NAME = "Tom Lowndes"
DEFAULT_SITE_DOMAIN = "tomlowndes.co.uk"
SLUG_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,39}$")
RESERVED_SLUGS = frozenset({
    "api", "sites", "cache", "shares", "reports", "default", "admin",
    "static", "public", "s", "data", "oauth",
})
LEGACY_FILES = (
    "settings.json",
    "dashboard.json",
    "clarity_cache.json",
    "clarity_quota.json",
)
SITE_JSON_FILES = LEGACY_FILES


def data_dir():
    return os.environ.get("SEO_BOARD_DATA", os.path.join(HERE, "data"))


def shares_dir():
    return os.environ.get("SHARES_DIR", os.path.join(HERE, "shares"))


def reports_dir():
    return os.environ.get("REPORTS_DIR", "/reports")


def sites_path():
    return os.path.join(data_dir(), "sites.json")


def sites_root():
    return os.path.join(data_dir(), "sites")


def valid_slug(slug):
    if not isinstance(slug, str) or not slug:
        return False
    if slug in RESERVED_SLUGS:
        return False
    if ".." in slug or "/" in slug or "\\" in slug or "\x00" in slug:
        return False
    return bool(SLUG_RE.fullmatch(slug))


class SiteError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status
        self.message = message


def _now_iso():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _strip_domain(value):
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if text.startswith("sc-domain:"):
        text = text.split(":", 1)[1].strip()
    text = re.sub(r"^https?://", "", text)
    text = text.split("/")[0].split("?")[0].split("#")[0]
    if text.startswith("www."):
        text = text[4:]
    text = text.rstrip(".")
    return text


def slugify_name(name):
    text = str(name or "").strip().lower()
    text = re.sub(r"[^a-z0-9]+", "-", text).strip("-")
    text = text[:40].strip("-")
    if not text or not valid_slug(text):
        return ""
    return text


def _legacy_settings():
    path = os.path.join(data_dir(), "settings.json")
    data = read_json(path, {})
    return data if isinstance(data, dict) else {}


def _copy_file(src, dest, mode=0o600):
    if not os.path.isfile(src):
        return
    folder = os.path.dirname(dest)
    if folder:
        os.makedirs(folder, exist_ok=True)
    if os.path.exists(dest):
        return
    shutil.copy2(src, dest)
    try:
        os.chmod(dest, mode)
    except OSError:
        pass


def _copy_tree(src, dest):
    if not os.path.isdir(src):
        return
    os.makedirs(dest, exist_ok=True)
    for name in os.listdir(src):
        from_path = os.path.join(src, name)
        to_path = os.path.join(dest, name)
        if os.path.isdir(from_path) and not os.path.islink(from_path):
            _copy_tree(from_path, to_path)
        elif os.path.isfile(from_path) and not os.path.exists(to_path):
            shutil.copy2(from_path, to_path)
            try:
                os.chmod(to_path, 0o600)
            except OSError:
                pass


def _default_registry(domain=None):
    return {
        "default_site": DEFAULT_SITE_SLUG,
        "sites": [{
            "slug": DEFAULT_SITE_SLUG,
            "name": DEFAULT_SITE_NAME,
            "domain": domain or DEFAULT_SITE_DOMAIN,
            "created_at": _now_iso(),
        }],
    }


def _migrate_legacy_into(slug):
    dest = os.path.join(sites_root(), slug)
    if not valid_slug(slug) or not _inside_dir(dest, sites_root()):
        return
    os.makedirs(dest, exist_ok=True)
    for name in LEGACY_FILES:
        _copy_file(os.path.join(data_dir(), name), os.path.join(dest, name), 0o600)
    _copy_tree(os.path.join(data_dir(), "cache"), os.path.join(dest, "cache"))


def ensure_sites():
    """Create the site registry and migrate legacy flat files without deleting them."""
    with _lock:
        _ensure_data()
        os.makedirs(sites_root(), exist_ok=True)
        registry_file = sites_path()
        if not os.path.exists(registry_file):
            legacy = _legacy_settings()
            domain = _strip_domain(legacy.get("gsc_site_url")) or DEFAULT_SITE_DOMAIN
            registry = _default_registry(domain)
            atomic_write(registry_file, registry, 0o600)
            _migrate_legacy_into(DEFAULT_SITE_SLUG)
        registry = _read_registry_unlocked()
        default = registry.get("default_site") or DEFAULT_SITE_SLUG
        if not valid_slug(default):
            default = DEFAULT_SITE_SLUG
            registry["default_site"] = default
        sites = registry.get("sites") if isinstance(registry.get("sites"), list) else []
        cleaned = []
        seen = set()
        for item in sites:
            if not isinstance(item, dict):
                continue
            slug = str(item.get("slug") or "").strip()
            if not valid_slug(slug) or slug in seen:
                continue
            seen.add(slug)
            cleaned.append({
                "slug": slug,
                "name": str(item.get("name") or slug).strip() or slug,
                "domain": _strip_domain(item.get("domain")),
                "created_at": str(item.get("created_at") or _now_iso()),
            })
        if default not in seen:
            cleaned.insert(0, {
                "slug": default if valid_slug(default) else DEFAULT_SITE_SLUG,
                "name": DEFAULT_SITE_NAME,
                "domain": DEFAULT_SITE_DOMAIN,
                "created_at": _now_iso(),
            })
            default = cleaned[0]["slug"]
            registry["default_site"] = default
        registry["sites"] = cleaned
        for item in cleaned:
            folder = site_dir(item["slug"], ensure=False)
            os.makedirs(folder, exist_ok=True)
            os.makedirs(os.path.join(folder, "cache"), exist_ok=True)
        return registry


def _read_registry_unlocked():
    data = read_json(sites_path(), None)
    if not isinstance(data, dict):
        return _default_registry()
    return data


def load_registry():
    ensure_sites()
    with _lock:
        return _read_registry_unlocked()


def default_site():
    registry = load_registry()
    slug = str(registry.get("default_site") or DEFAULT_SITE_SLUG)
    return slug if valid_slug(slug) else DEFAULT_SITE_SLUG


def list_sites():
    registry = load_registry()
    return {
        "default_site": default_site(),
        "sites": [dict(item) for item in registry.get("sites") or []],
    }


def get_site(slug):
    if not valid_slug(slug):
        return None
    for item in list_sites()["sites"]:
        if item["slug"] == slug:
            return dict(item)
    return None


def resolve_site(slug, explicit=False):
    """Return a known site slug.

    When explicit is True, a missing or invalid slug raises SiteError
    instead of falling back to the default site.
    """
    ensure_sites()
    if slug is None or str(slug).strip() == "":
        if explicit:
            raise SiteError(400, "Choose a website.")
        return default_site()
    text = str(slug).strip()
    if not valid_slug(text):
        raise SiteError(400, "That website name is not valid.")
    if not get_site(text):
        raise SiteError(404, "That website was not found.")
    return text


def site_dir(slug=None, ensure=True):
    if ensure:
        ensure_sites()
    resolved = slug if slug else default_site()
    if not valid_slug(resolved):
        raise SiteError(400, "That website name is not valid.")
    root = sites_root()
    path = os.path.join(root, resolved)
    if not _inside_dir(path, root):
        raise SiteError(400, "That website name is not valid.")
    if ensure:
        os.makedirs(path, exist_ok=True)
        cache = os.path.join(path, "cache")
        os.makedirs(cache, exist_ok=True)
        if not _inside_dir(cache, path):
            raise SiteError(400, "That website name is not valid.")
    return path


def _save_registry(registry):
    atomic_write(sites_path(), registry, 0o600)


def create_site(name, domain="", slug=None):
    ensure_sites()
    label = str(name or "").strip()
    if not label:
        raise SiteError(400, "Enter a website name.")
    if len(label) > 80:
        raise SiteError(400, "Website names can be at most 80 characters.")
    host = _strip_domain(domain)
    wanted = str(slug or "").strip() or slugify_name(label) or slugify_name(host)
    if not wanted:
        raise SiteError(400, "Enter a short website id using lowercase letters, numbers and hyphens.")
    if not valid_slug(wanted):
        raise SiteError(400, "That website id is not valid.")
    with _lock:
        registry = _read_registry_unlocked()
        existing = {item.get("slug") for item in registry.get("sites") or []}
        final = wanted
        n = 2
        while final in existing:
            suffix = "-%d" % n
            final = (wanted[: max(1, 40 - len(suffix))] + suffix)
            n += 1
            if n > 99:
                raise SiteError(400, "Could not create a unique website id.")
        if not valid_slug(final):
            raise SiteError(400, "That website id is not valid.")
        item = {
            "slug": final,
            "name": label,
            "domain": host,
            "created_at": _now_iso(),
        }
        registry.setdefault("sites", []).append(item)
        _save_registry(registry)
        folder = site_dir(final)
        os.makedirs(os.path.join(folder, "cache"), exist_ok=True)
        return dict(item)


def update_site(slug, name=None, domain=None):
    resolved = resolve_site(slug, explicit=True)
    with _lock:
        registry = _read_registry_unlocked()
        found = None
        for item in registry.get("sites") or []:
            if item.get("slug") == resolved:
                found = item
                break
        if not found:
            raise SiteError(404, "That website was not found.")
        if name is not None:
            label = str(name).strip()
            if not label:
                raise SiteError(400, "Enter a website name.")
            if len(label) > 80:
                raise SiteError(400, "Website names can be at most 80 characters.")
            found["name"] = label
        if domain is not None:
            found["domain"] = _strip_domain(domain)
        _save_registry(registry)
        return dict(found)


def delete_site(slug):
    resolved = resolve_site(slug, explicit=True)
    registry = load_registry()
    if resolved == registry.get("default_site"):
        raise SiteError(400, "The default website cannot be deleted.")
    sites = registry.get("sites") or []
    if len(sites) <= 1:
        raise SiteError(400, "The last remaining website cannot be deleted.")
    with _lock:
        registry = _read_registry_unlocked()
        registry["sites"] = [item for item in registry.get("sites") or [] if item.get("slug") != resolved]
        _save_registry(registry)
        folder = os.path.join(sites_root(), resolved)
        if valid_slug(resolved) and _inside_dir(folder, sites_root()) and os.path.isdir(folder):
            shutil.rmtree(folder)
    return list_sites()


def reports_dir_for_site(slug=None):
    resolved = resolve_site(slug, explicit=slug is not None and str(slug).strip() != "")
    root = reports_dir()
    if not root:
        return ""
    if resolved == default_site():
        return root
    path = os.path.join(root, resolved)
    if not _inside_dir(path, root):
        raise SiteError(400, "That website name is not valid.")
    return path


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


def list_reports(reports_path=None, site_slug=None):
    """Return metadata for regular PDF files in the reports folder. Never raises."""
    if reports_path is not None:
        root = reports_path
    elif site_slug is not None:
        try:
            root = reports_dir_for_site(site_slug)
        except SiteError:
            return []
    else:
        root = reports_dir()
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


def resolve_report_file(filename, reports_path=None, site_slug=None):
    """Return the real path of a PDF inside reports_dir, or None if missing.

    Raises ValueError when the filename is not a safe basename.
    """
    if not valid_report_name(filename):
        raise ValueError("That report name is not valid.")
    if reports_path is not None:
        root = reports_path
    elif site_slug is not None:
        root = reports_dir_for_site(site_slug)
    else:
        root = reports_dir()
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


def reports_payload(reports_path=None, site_slug=None):
    reports = list_reports(reports_path, site_slug=site_slug)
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
    configured = bool(pdf_webhook(site_slug)[0])
    return {
        "reports": reports,
        "packs": packs,
        "other_reports": other,
        "generate_configured": configured,
    }


def pdf_webhook(site_slug=None):
    """Return (url, secret) for PDF generation. Env fallback is default-site only."""
    resolved = resolve_site(site_slug) if site_slug else default_site()
    settings = load_settings(resolved)
    url = (settings.get("n8n_pdf_webhook_url") or "").strip()
    secret = (settings.get("n8n_pdf_webhook_secret") or "").strip()
    if url:
        return url, secret
    if resolved == default_site():
        return (
            (os.environ.get("N8N_PDF_WEBHOOK_URL") or "").strip(),
            (os.environ.get("N8N_PDF_WEBHOOK_SECRET") or "").strip(),
        )
    return "", ""


def settings_path(site_slug=None):
    return os.path.join(site_dir(site_slug), "settings.json")


def dashboard_path(site_slug=None):
    return os.path.join(site_dir(site_slug), "dashboard.json")


def clarity_cache_path(site_slug=None):
    return os.path.join(site_dir(site_slug), "clarity_cache.json")


def clarity_quota_path(site_slug=None):
    return os.path.join(site_dir(site_slug), "clarity_quota.json")


def cache_dir(site_slug=None):
    path = os.path.join(site_dir(site_slug), "cache")
    os.makedirs(path, exist_ok=True)
    return path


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


def load_settings(site_slug=None):
    with _lock:
        data = read_json(settings_path(site_slug), {})
        return data if isinstance(data, dict) else {}


def save_settings(updates, site_slug=None):
    """Merge updates into settings.json. Empty secret values are ignored."""
    with _lock:
        current = load_settings(site_slug)
        for key, value in updates.items():
            if key in SECRET_KEYS and (value is None or str(value).strip() == ""):
                continue
            if value is None:
                current.pop(key, None)
            else:
                current[key] = value
        atomic_write(settings_path(site_slug), current, 0o600)
        return current


def clear_keys(*keys, site_slug=None):
    with _lock:
        current = load_settings(site_slug)
        for key in keys:
            current.pop(key, None)
        atomic_write(settings_path(site_slug), current, 0o600)
        return current


def hint(value):
    text = (value or "").strip()
    return text[-4:] if text else None


def ahrefs_key(site_slug=None):
    resolved = resolve_site(site_slug) if site_slug else default_site()
    key = (load_settings(resolved).get("ahrefs_key") or "").strip()
    if key:
        return key
    if resolved == default_site():
        return (os.environ.get("AHREFS_API_KEY", "") or "").strip()
    return ""


def public_settings(redirect_uri=None, site_slug=None):
    resolved = resolve_site(site_slug) if site_slug else default_site()
    s = load_settings(resolved)
    ahrefs = ahrefs_key(resolved)
    secret = (s.get("google_client_secret") or "").strip()
    clarity = (s.get("clarity_token") or "").strip()
    refresh = (s.get("google_refresh_token") or "").strip()
    webhook_secret = (s.get("n8n_pdf_webhook_secret") or "").strip()
    webhook_url = (s.get("n8n_pdf_webhook_url") or "").strip()
    site = get_site(resolved) or {}
    out = {
        "site": resolved,
        "site_name": site.get("name") or resolved,
        "site_domain": site.get("domain") or "",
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
        "n8n_pdf_webhook_url": webhook_url or None,
        "n8n_pdf_webhook_secret_set": bool(webhook_secret),
        "n8n_pdf_webhook_secret_hint": hint(webhook_secret),
    }
    if redirect_uri:
        out["google_redirect_uri"] = redirect_uri
    return out


def source_status(site_slug=None):
    s = public_settings(site_slug=site_slug)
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


def load_dashboard(site_slug=None):
    with _lock:
        raw = read_json(dashboard_path(site_slug), None)
        if raw is None:
            return default_dashboard()
        try:
            cleaned = validate_dashboard(raw, ignore_unknown=True)
        except ValueError:
            return default_dashboard()
        if not cleaned["widgets"]:
            return default_dashboard()
        return cleaned


def save_dashboard(payload, site_slug=None):
    cleaned = validate_dashboard(payload)
    with _lock:
        atomic_write(dashboard_path(site_slug), cleaned, 0o600)
        return cleaned
