import json
import time
from pathlib import Path

APP_DATA_DIR = Path(__file__).resolve().parent.parent / ".livin_data"
CONFIG_FILE = APP_DATA_DIR / "config.json"
PERMISSION_FILE = APP_DATA_DIR / "screen_permission.json"


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _ensure_dir() -> None:
    APP_DATA_DIR.mkdir(parents=True, exist_ok=True)


def load_config() -> dict:
    if not CONFIG_FILE.exists():
        return {"api_keys": {}}
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {"api_keys": {}}
        data.setdefault("api_keys", {})
        return data
    except Exception:
        return {"api_keys": {}}


def save_api_key(provider: str, api_key: str) -> dict:
    """Save a provider API key inside the app data folder."""
    key = provider.strip().lower()
    cleaned = api_key.strip()
    if not cleaned:
        raise ValueError("API key cannot be empty")
    _ensure_dir()
    cfg = load_config()
    if key != "serper":
        cfg["provider"] = key
    cfg.setdefault("api_keys", {})[key] = cleaned
    cfg["updated_at"] = _now_iso()
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg


def get_stored_api_key(provider: str) -> str | None:
    """Read a provider API key from the app data folder if present."""
    key = provider.strip().lower()
    cfg = load_config()
    val = cfg.get("api_keys", {}).get(key)
    return val.strip() if isinstance(val, str) and val.strip() else None


def get_screen_permission() -> dict | None:
    """Load the saved screen-reading and control permission evidence."""
    if not PERMISSION_FILE.exists():
        return None
    try:
        data = json.loads(PERMISSION_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def has_screen_permission() -> bool:
    record = get_screen_permission()
    return bool(record and record.get("granted") is True)


def has_control_permission() -> bool:
    record = get_screen_permission()
    return bool(record and record.get("control_granted") is True)


def save_screen_permission(
    granted: bool,
    method: str = "gui_dialog",
    control_granted: bool | None = None,
) -> dict:
    """Persist screen-reading (and optional device-control) permission decision and timestamp as evidence."""
    _ensure_dir()
    existing = get_screen_permission() or {}
    if control_granted is None:
        control_granted = existing.get("control_granted", False)
    record = {
        "app": "Livin",
        "permission": "screen_capture",
        "granted": bool(granted),
        "control_permission": "device_control",
        "control_granted": bool(control_granted),
        "timestamp": _now_iso(),
        "method": method,
        "evidence_file": str(PERMISSION_FILE),
    }
    PERMISSION_FILE.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def save_control_permission(granted: bool, method: str = "tui") -> dict:
    """Persist mouse/keyboard control permission alongside screen permission evidence."""
    existing = get_screen_permission() or {}
    screen_granted = bool(existing.get("granted", False))
    return save_screen_permission(
        granted=screen_granted,
        method=method,
        control_granted=bool(granted),
    )


def normalize_telegram_url(url: str) -> str:
    """Normalize a Telegram bot URL to https://t.me/<username>."""
    raw = (url or "").strip()
    if raw.startswith("t.me/"):
        raw = "https://" + raw
    elif raw.startswith("http://t.me/"):
        raw = "https://" + raw[len("http://"):]
    return raw.rstrip("/")


def is_valid_telegram_url(url: str) -> bool:
    """Return True if url matches https://t.me/<username>."""
    import re
    norm = normalize_telegram_url(url)
    return bool(re.fullmatch(r"https://t\.me/[A-Za-z0-9_]{5,64}", norm))


def get_telegram_config() -> dict:
    """Load saved Telegram connection config from .livin_data/config.json."""
    cfg = load_config()
    tg = cfg.get("telegram")
    return tg if isinstance(tg, dict) else {}


def get_telegram_url() -> str | None:
    val = get_telegram_config().get("url")
    return val.strip() if isinstance(val, str) and val.strip() else None


def get_telegram_token() -> str | None:
    val = get_telegram_config().get("token")
    return val.strip() if isinstance(val, str) and val.strip() else None


def save_telegram_config(url: str | None = None, token: str | None = None) -> dict:
    """Persist Telegram bot URL and/or API token in .livin_data/config.json."""
    _ensure_dir()
    cfg = load_config()
    tg = cfg.get("telegram")
    if not isinstance(tg, dict):
        tg = {}
    if url is not None:
        cleaned_url = normalize_telegram_url(url)
        if not is_valid_telegram_url(cleaned_url):
            raise ValueError("Invalid Telegram URL. Expected format: https://t.me/YourBotUsername")
        tg["url"] = cleaned_url
    if token is not None:
        cleaned_token = token.strip()
        if not cleaned_token:
            raise ValueError("Telegram bot token cannot be empty")
        tg["token"] = cleaned_token
    tg["updated_at"] = _now_iso()
    cfg["telegram"] = tg
    cfg["updated_at"] = _now_iso()
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return tg


SUPPORTED_API_PROVIDERS = ("gemini", "groq", "grok", "openai", "claude", "openrouter")


def get_active_provider() -> str | None:
    """Return the active LLM provider saved in .livin_data/config.json, if any."""
    cfg = load_config()
    val = cfg.get("provider")
    return val.strip().lower() if isinstance(val, str) and val.strip() else None


def set_active_provider(provider: str) -> dict:
    """Set the active LLM provider in .livin_data/config.json."""
    key = provider.strip().lower()
    _ensure_dir()
    cfg = load_config()
    cfg["provider"] = key
    cfg["updated_at"] = _now_iso()
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    return cfg


def get_all_stored_api_keys() -> dict[str, bool]:
    """Return saved status (True/False) for every supported provider."""
    return {p: bool(get_stored_api_key(p)) for p in SUPPORTED_API_PROVIDERS}


def has_any_api_key() -> bool:
    """Return True if at least one supported LLM provider API key is saved."""
    return any(get_stored_api_key(p) for p in SUPPORTED_API_PROVIDERS)


def get_missing_setup_steps(provider: str | None = None) -> list[str]:
    """Return ordered list of missing onboarding items that must be collected."""
    missing = []
    if not has_screen_permission():
        missing.append("screen_permission")
    if not has_control_permission():
        missing.append("control_permission")
    if not get_telegram_token():
        missing.append("telegram_token")
    if not get_telegram_url():
        missing.append("telegram_url")
    if provider is not None:
        key = provider.strip().lower()
        if key != "ollama" and not get_stored_api_key(key):
            missing.append("api_key_setup")
    elif not has_any_api_key():
        missing.append("api_key_setup")
    return missing


def ensure_setup_gui(provider: str) -> tuple[str | None, bool]:
    """Prompt via native dialogs at startup for missing LLM API key, mandatory Serper key, and screen permission."""
    key = provider.strip().lower()
    stored_key = None if key == "ollama" else get_stored_api_key(key)
    serper_key = get_stored_api_key("serper")
    need_key = key != "ollama" and not stored_key
    need_serper = not serper_key
    need_perm = not has_screen_permission()

    if not need_key and not need_serper and not need_perm:
        return stored_key, True

    import tkinter as tk
    from tkinter import messagebox, simpledialog

    root = tk.Tk()
    root.withdraw()
    root.attributes("-topmost", True)
    try:
        if need_key:
            entered = simpledialog.askstring(
                "Livin Setup — API Key",
                f"Enter your API key for '{key}':\n(Stored locally in .livin_data/config.json)",
                show="*",
                parent=root,
            )
            if not entered or not entered.strip():
                raise ValueError(f"API key for '{key}' is required to start.")
            save_api_key(key, entered.strip())
            stored_key = entered.strip()

        if need_serper:
            entered_serper = simpledialog.askstring(
                "Livin Setup — Serper.dev API Key (Required)",
                "Enter your Serper.dev API key for web search:\n(Stored locally in .livin_data/config.json)",
                show="*",
                parent=root,
            )
            if not entered_serper or not entered_serper.strip():
                raise ValueError("Serper.dev API key is mandatory to start.")
            save_api_key("serper", entered_serper.strip())

        if need_perm:
            granted = messagebox.askyesno(
                "Livin Setup — Screen Permission",
                "Livin needs permission to capture and read your screen to automate tasks.\n\n"
                "Your decision will be saved as evidence in .livin_data/screen_permission.json.\n\n"
                "Do you grant permission?",
                parent=root,
            )
            save_screen_permission(bool(granted), method="gui_dialog")
            if not granted:
                return stored_key, False
    finally:
        root.destroy()

    return stored_key, has_screen_permission()
