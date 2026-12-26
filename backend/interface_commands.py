"""All slash-command handler functions for Livin's interface.py (single-threaded, no locks)."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from rich.markup import escape
from textual.widgets import RichLog

from setup_store import (
    get_active_provider,
    get_all_stored_api_keys,
    get_stored_api_key,
    get_telegram_token,
    get_telegram_url,
    has_control_permission,
    has_screen_permission,
)

BACKEND_DIR = Path(__file__).resolve().parent
TELEGRAM_SCRIPT = BACKEND_DIR / "telegram" / "telegram_bot.py"

GOLD, MUTED, GREEN, RED = "#F2CB4E", "#A8A08A", "#9CCB7A", "#E06C75"

COMMANDS = {
    "/help": "show all commands",
    "/apikeys": "add / update API keys (Gemini, Groq, Grok, OpenAI, Claude, OpenRouter, Serper)",
    "/teleConnect": "start & connect the Telegram bot",
    "/status": "check agent & saved setup",
    "/updateBot": "update Telegram bot token & URL",
    "/stop": "stop the current task",
    "/clear": "clear the screen",
    "/exit": "quit Livin",
}


def help_func(app) -> None:
    """List every available slash command."""
    for name, desc in COMMANDS.items():
        app.log_line(f"  [{GOLD}]{name:<13}[/][{MUTED}]{desc}[/]")


def apikeys_update(app) -> None:
    """Open the interactive API Keys Manager page."""
    app._check_and_start_setup(force_steps=["apikeys_select"])


def connect_to_tele(app) -> None:
    """Start the Telegram bot subprocess and stream all its output live into the terminal UI."""
    if app.telegram_proc is not None and app.telegram_proc.poll() is None:
        app.log_line(f"[{GREEN}]✓[/] Telegram bot is already running (pid={app.telegram_proc.pid}).")
        return
    if not TELEGRAM_SCRIPT.exists():
        app.log_line(f"[{RED}]✗[/] Telegram bot script not found: {escape(str(TELEGRAM_SCRIPT))}")
        return
    if not get_telegram_token():
        app.log_line(f"[{GOLD}]![/] Telegram bot token missing. Run /updateBot first.")
        return
    import os

    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    kwargs = {
        "cwd": str(BACKEND_DIR),
        "stdout": subprocess.PIPE,
        "stderr": subprocess.STDOUT,
        "text": True,
        "encoding": "utf-8",
        "errors": "replace",
        "bufsize": 1,
        "env": env,
    }
    if sys.platform == "win32":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        app.telegram_proc = subprocess.Popen([sys.executable, "-u", str(TELEGRAM_SCRIPT)], **kwargs)
        app.log_line(f"[{GREEN}]✓[/] Telegram bot started (pid={app.telegram_proc.pid}).")

        import threading

        def _stream_telegram_logs(proc):
            try:
                if proc.stdout is None:
                    return
                for raw_line in proc.stdout:
                    line = raw_line.rstrip()
                    if not line:
                        continue
                    try:
                        app.call_from_thread(app.log_line, f"[{MUTED}]{escape(line)}[/]")
                    except Exception:
                        break
            except Exception:
                pass

        threading.Thread(target=_stream_telegram_logs, args=(app.telegram_proc,), daemon=True).start()
    except Exception as exc:
        app.log_line(f"[{RED}]✗[/] Failed to start Telegram bot: {escape(str(exc))}")


def get_livin_status(app) -> None:
    """Print permissions, Telegram status, active provider, and saved API keys."""
    sp = has_screen_permission()
    cp = has_control_permission()
    app.log_line(f"  Screen permission:  [{GREEN if sp else RED}]{'granted' if sp else 'missing'}[/]")
    app.log_line(f"  Control permission: [{GREEN if cp else RED}]{'granted' if cp else 'missing'}[/]")

    tg_url = get_telegram_url()
    tg_tok = get_telegram_token()
    app.log_line(f"  Telegram token:     [{GREEN if tg_tok else RED}]{'saved' if tg_tok else 'missing'}[/]")
    app.log_line(f"  Telegram URL:       [{GREEN if tg_url else RED}]{escape(tg_url) if tg_url else 'missing'}[/]")

    tg_running = app.telegram_proc is not None and app.telegram_proc.poll() is None
    tg_label = f"running (pid={app.telegram_proc.pid})" if tg_running else "off (type /teleConnect)"
    app.log_line(f"  Telegram bot:       [{GREEN if tg_running else MUTED}]{escape(tg_label)}[/]")

    active = get_active_provider()
    app.log_line(f"  Active provider:    [{GOLD}]{escape(active) if active else 'none'}[/]")
    for prov, is_saved in get_all_stored_api_keys().items():
        mark = f" [{GOLD}](active)[/]" if prov == active else ""
        app.log_line(f"    {prov:<12} [{GREEN if is_saved else MUTED}]{'saved' if is_saved else 'not set'}[/]{mark}")
    serper_saved = bool(get_stored_api_key("serper"))
    app.log_line(f"    {'serper':<12} [{GREEN if serper_saved else MUTED}]{'saved' if serper_saved else 'optional (not set)'}[/]")


def update_bot(app) -> None:
    """Re-run Telegram bot token & URL setup."""
    app._telegram_guide_shown = False
    app._check_and_start_setup(force_steps=["telegram_token", "telegram_url"])


def stop_all(app) -> None:
    """Stop the current running terminal task, cancel workers, and stop any running Telegram task."""
    if app.stop_event is not None:
        app.stop_event.set()
    try:
        app.workers.cancel_all()
    except Exception:
        pass
    if app.telegram_proc is not None and app.telegram_proc.poll() is None:
        app._stop_telegram_proc()
        app.log_line(f"[{GOLD}]![/] Stopped Telegram bot to cancel active Telegram tasks. Run /teleConnect to reconnect.")
    app.is_busy = False
    app._set_thinking(None)
    app._set_state("ready", GREEN)
    app.log_line(f"[{GREEN}]✓[/] All tasks stopped.")


def clear_screen(app) -> None:
    """Clear the terminal log area."""
    app.query_one("#logs", RichLog).clear()


def quit_app(app) -> None:
    """Stop running task and Telegram bot subprocess, then exit."""
    stop_all(app)
    app._stop_telegram_proc()
    app.exit()


COMMAND_HANDLERS = {
    "/help": help_func,
    "/apikeys": apikeys_update,
    "/teleConnect": connect_to_tele,
    "/status": get_livin_status,
    "/updateBot": update_bot,
    "/stop": stop_all,
    "/clear": clear_screen,
    "/exit": quit_app,
}
