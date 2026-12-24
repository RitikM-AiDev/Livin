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
    """Load the saved screen-reading permission evidence."""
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


def save_screen_permission(granted: bool, method: str = "gui_dialog") -> dict:
    """Persist screen-reading permission decision and timestamp as evidence."""
    _ensure_dir()
    record = {
        "app": "Livin",
        "permission": "screen_capture",
        "granted": bool(granted),
        "timestamp": _now_iso(),
        "method": method,
        "evidence_file": str(PERMISSION_FILE),
    }
    PERMISSION_FILE.write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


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
