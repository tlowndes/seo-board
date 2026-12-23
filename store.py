"""Server-side settings and small JSON files. Secrets never leave this process in full."""
import json
import os
import threading

HERE = os.path.dirname(os.path.abspath(__file__))
_lock = threading.RLock()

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


def settings_path():
    return os.path.join(data_dir(), "settings.json")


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
