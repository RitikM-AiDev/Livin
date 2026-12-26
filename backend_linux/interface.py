import display_fix  # noqa: F401
import atexit
import json
import os
import platform
import subprocess
import sys
import threading
import time
from pathlib import Path

import requests
from rich.markup import escape
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Input, OptionList, RichLog, Static
from textual.widgets.option_list import Option

BACKEND_DIR = Path(__file__).resolve().parent
SERVER_SCRIPT = BACKEND_DIR / "server.py"
SERVER_LOG = BACKEND_DIR.parent / ".livin_data" / "server.log"
SERVER_PORT = int(os.getenv("LIVIN_PORT", "47321"))
SERVER_URL = os.getenv("LIVIN_SERVER_URL", f"http://127.0.0.1:{SERVER_PORT}").rstrip("/")
_LOCAL_HTTP = requests.Session()
_LOCAL_HTTP.trust_env = False

from setup_store import (
    CONFIG_FILE,
    PERMISSION_FILE,
    SUPPORTED_API_PROVIDERS,
    get_active_provider,
    get_all_stored_api_keys,
    get_missing_setup_steps,
    get_stored_api_key,
    get_telegram_token,
    get_telegram_url,
    has_control_permission,
    has_screen_permission,
    is_valid_telegram_url,
    normalize_telegram_url,
    save_api_key,
    save_control_permission,
    save_screen_permission,
    save_telegram_config,
)

GOLD, MUTED, GREEN, RED = "#F2CB4E", "#A8A08A", "#9CCB7A", "#E06C75"
TELEGRAM_GUIDE_VIDEO = "https://www.youtube.com/watch?v=DRilJ2Xj_9U"

PROVIDER_LABELS = {
    "gemini": "Google Gemini",
    "groq": "Groq",
    "grok": "xAI Grok",
    "openai": "OpenAI",
    "claude": "Anthropic Claude",
    "openrouter": "OpenRouter",
    "serper": "Serper.dev (optional)",
}
OPTIONAL_API_PROVIDERS = ("serper",)

COMMANDS = {
    "/help": "show all commands",
    "/apikeys": "add / update API keys (Gemini, Groq, Grok, OpenAI, Claude, OpenRouter, Serper)",
    "/teleConnect": "start & connect the Telegram bot server",
    "/status": "check agent & saved setup",
    "/pair": "update Telegram bot URL & token",
    "/stop": "cancel & stop ALL current and previous tasks",
    "/new": "clear the screen",
    "/exit": "quit & stop server",
}


class LivinApp(App):
    CSS = """
    Screen { background: #121110; color: #E6E3D8; }
    #window { border: round #3A3420; }
    #titlebar { height: 2; background: #1A1813; border-bottom: heavy #F2CB4E; padding: 0 2; }
    #titlebar Static { width: 1fr; }
    #path { text-align: center; color: #A8A08A; }
    #state { text-align: right; color: #9CCB7A; }
    #logs { height: 1fr; background: #121110; padding: 1 2; }
    #menu { display: none; height: auto; max-height: 9; margin: 0 2;
            background: #1A1813; border: round #3A3420; }
    #menu > .option-list--option-highlighted {
        background: #F2CB4E; color: #121212; text-style: bold; }
    #command { margin: 0 2; background: #121110; border: round #F2CB4E; }
    #statusbar { height: 1; background: #1A1813; color: #A8A08A; padding: 0 2; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.setup_queue: list[str] = []
        self.setup_step: str | None = None
        self.selected_provider: str | None = None
        self._telegram_guide_shown = False
        self.server_proc: subprocess.Popen | None = None
        self.convo_id: str | None = None
        self.active_run_id: str | None = None
        self._last_tg_msg_id = 0
        self._tg_poller_started = False
        atexit.register(self._stop_server)

    def compose(self) -> ComposeResult:
        with Vertical(id="window"):
            with Horizontal(id="titlebar"):
                yield Static(f"[b {GOLD}]◆ LIVIN AGENT[/]")
                yield Static(f"{platform.system()} Automation Agent", id="path")
                yield Static("● setup", id="state")
            yield RichLog(id="logs", markup=True, wrap=True)
            yield OptionList(id="menu")
            yield Input(placeholder="Enter a task, or / for commands", id="command")
            yield Static("↑↓ move · enter select · esc close · ctrl+q quit", id="statusbar")

    def on_mount(self) -> None:
        self.query_one("#menu", OptionList).can_focus = False
        self.query_one("#command", Input).focus()
        self._check_and_start_setup()

    def on_unmount(self) -> None:
        self._stop_server()

    def _is_server_alive(self) -> bool:
        try:
            resp = _LOCAL_HTTP.get(f"{SERVER_URL}/api/status", timeout=1.0)
            return resp.ok
        except Exception:
            return False

    def _ensure_server_running(self) -> None:
        if self.server_proc is not None and self.server_proc.poll() is None:
            return
        if self._is_server_alive():
            self.log_line(f"[{GREEN}]✓[/] Backend server already running at {SERVER_URL}")
            return
        if not SERVER_SCRIPT.exists():
            self.log_line(f"[{RED}]✗[/] server.py not found at {escape(str(SERVER_SCRIPT))}")
            return
        SERVER_LOG.parent.mkdir(parents=True, exist_ok=True)
        try:
            log_file = open(SERVER_LOG, "w", encoding="utf-8", errors="replace")
        except Exception:
            log_file = subprocess.DEVNULL
        kwargs = {
            "cwd": str(BACKEND_DIR),
            "stdout": log_file,
            "stderr": subprocess.STDOUT if log_file is not subprocess.DEVNULL else subprocess.DEVNULL,
        }
        if sys.platform == "win32":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            self.server_proc = subprocess.Popen([sys.executable, "-u", str(SERVER_SCRIPT)], **kwargs)
            self.log_line(f"[{GOLD}]…[/] Starting backend server ({SERVER_URL})...")
            threading.Thread(target=self._wait_for_server, daemon=True).start()
        except Exception as exc:
            self.log_line(f"[{RED}]✗[/] Failed to start server.py: {escape(str(exc))}")

    def _wait_for_server(self) -> None:
        for _ in range(30):
            if self.server_proc is None or self.server_proc.poll() is not None:
                code = self.server_proc.returncode if self.server_proc is not None else "?"
                self.call_from_thread(
                    self.log_line,
                    f"[{RED}]✗[/] server.py exited unexpectedly (code={code}). Log: {escape(str(SERVER_LOG))}",
                )
                try:
                    if SERVER_LOG.exists():
                        tail = SERVER_LOG.read_text(encoding="utf-8", errors="replace").strip().splitlines()[-12:]
                        for line in tail:
                            self.call_from_thread(self.log_line, f"  [{MUTED}]{escape(line)}[/]")
                except Exception:
                    pass
                return
            if self._is_server_alive():
                self.call_from_thread(self.log_line, f"[{GREEN}]✓[/] Backend server running at {SERVER_URL} (Telegram OFF — type /teleConnect to start)")
                self._start_telegram_poller()
                return
            time.sleep(0.3)
        self.call_from_thread(self.log_line, f"[{GOLD}]![/] Backend server is taking longer than expected to respond.")

    def _stop_server(self) -> None:
        proc = self.server_proc
        self.server_proc = None
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except Exception:
                pass
        except Exception:
            pass

    def _submit_task_to_llm(self, task: str) -> None:
        self._ensure_server_running()
        provider = get_active_provider() or "gemini"
        self._set_state("running", GOLD)
        self.log_line(f"  [{MUTED}]Dispatching task to {escape(provider)}...[/]")
        threading.Thread(target=self._run_task_worker, args=(task, provider), daemon=True).start()

    def _run_task_direct(self, task: str, provider: str) -> None:
        """Fallback when server.py HTTP is unavailable: run llm_.automation directly in background thread."""
        import llm_
        stop_ev = threading.Event()
        self._direct_stop_event = stop_ev
        self.call_from_thread(self.log_line, f"  [{GOLD}]![/] Running task directly ({escape(provider)})...")

        def on_ev(ev: dict):
            etype = ev.get("type")
            if etype == "cycle_start":
                self.call_from_thread(
                    self.log_line,
                    f"\n[{MUTED}]--- Cycle {ev.get('cycle')}/{ev.get('max_cycles')} ---[/]",
                )
            elif etype == "plan":
                reason = (ev.get("result") or {}).get("reason")
                if reason:
                    self.call_from_thread(self.log_line, f"  {escape(reason)}")
            elif etype == "action":
                fn = (ev.get("action") or {}).get("function_name", "action")
                self.call_from_thread(self.log_line, f"  [{GOLD}]→[/] {escape(fn)}")
            elif etype == "action_error":
                self.call_from_thread(
                    self.log_line,
                    f"  [{RED}]✗[/] {escape(str(ev.get('function_name')))}: {escape(str(ev.get('error')))}",
                )
            elif etype == "error":
                self.call_from_thread(self.log_line, f"  [{RED}]![/] {escape(str(ev.get('message')))}")
            elif etype == "completed":
                self.call_from_thread(self.log_line, f"\n[{GREEN}]✓ Completed:[/] {escape(str(ev.get('message') or ''))}")
            elif etype == "stopped":
                self.call_from_thread(self.log_line, f"\n[{GOLD}][STOPPED][/] {escape(str(ev.get('message') or ''))}")

        try:
            llm_.automation(task=task, provider=provider, max_cycles=100, on_event=on_ev, stop_event=stop_ev)
        finally:
            if getattr(self, "_direct_stop_event", None) is stop_ev:
                self._direct_stop_event = None

    def _run_task_worker(self, task: str, provider: str) -> None:
        try:
            for _ in range(20):
                if self._is_server_alive():
                    break
                time.sleep(0.25)
            if not self._is_server_alive():
                self._run_task_direct(task, provider)
                return

            if not self.convo_id:
                res = _LOCAL_HTTP.post(
                    f"{SERVER_URL}/api/conversations",
                    json={"title": f"CLI: {task[:36]}", "provider": provider},
                    timeout=10,
                )
                res.raise_for_status()
                self.convo_id = res.json()["id"]

            msg_res = _LOCAL_HTTP.post(
                f"{SERVER_URL}/api/conversations/{self.convo_id}/messages",
                json={"content": task, "provider": provider, "maxCycles": 100},
                timeout=10,
            )
            if msg_res.status_code == 404:
                res = _LOCAL_HTTP.post(
                    f"{SERVER_URL}/api/conversations",
                    json={"title": f"CLI: {task[:36]}", "provider": provider},
                    timeout=10,
                )
                res.raise_for_status()
                self.convo_id = res.json()["id"]
                msg_res = _LOCAL_HTTP.post(
                    f"{SERVER_URL}/api/conversations/{self.convo_id}/messages",
                    json={"content": task, "provider": provider, "maxCycles": 100},
                    timeout=10,
                )
            msg_res.raise_for_status()
            run_id = msg_res.json()["runId"]
            self.active_run_id = run_id
            self.call_from_thread(self.log_line, f"  [{MUTED}]Started run {run_id[:8]} ({escape(provider)})[/]")

            with _LOCAL_HTTP.get(f"{SERVER_URL}/api/runs/{run_id}/events", stream=True, timeout=600) as stream:
                for raw_line in stream.iter_lines(chunk_size=1, decode_unicode=True):
                    if not raw_line or not raw_line.startswith("data: "):
                        continue
                    ev = json.loads(raw_line[6:])
                    etype = ev.get("type")
                    if etype == "cycle_start":
                        self.call_from_thread(
                            self.log_line,
                            f"\n[{MUTED}]--- Cycle {ev.get('cycle')}/{ev.get('max_cycles')} ---[/]",
                        )
                    elif etype == "plan":
                        reason = (ev.get("result") or {}).get("reason")
                        if reason:
                            self.call_from_thread(self.log_line, f"  {escape(reason)}")
                    elif etype == "action":
                        act = ev.get("action") or {}
                        fn = act.get("function_name", "action")
                        self.call_from_thread(self.log_line, f"  [{GOLD}]→[/] {escape(fn)}")
                    elif etype == "action_error":
                        self.call_from_thread(
                            self.log_line,
                            f"  [{RED}]✗[/] {escape(str(ev.get('function_name')))}: {escape(str(ev.get('error')))}",
                        )
                    elif etype == "error":
                        self.call_from_thread(
                            self.log_line,
                            f"  [{RED}]![/] {escape(str(ev.get('message')))}",
                        )
                    elif etype in ("info", "waiting", "stopped"):
                        self.call_from_thread(
                            self.log_line,
                            f"  [{MUTED}]{escape(str(ev.get('message') or etype))}[/]",
                        )
                    elif etype == "done":
                        status = ev.get("status", "completed")
                        msg = ev.get("message") or ""
                        if status == "completed":
                            self.call_from_thread(self.log_line, f"\n[{GREEN}]✓ Completed:[/] {escape(msg)}")
                        else:
                            self.call_from_thread(self.log_line, f"\n[{GOLD}][{escape(status.upper())}][/] {escape(msg)}")
                        break
        except Exception as exc:
            self.call_from_thread(self.log_line, f"[{RED}]✗ Task error:[/] {escape(str(exc))}")
        finally:
            self.active_run_id = None
            self.call_from_thread(self._set_state, "ready", GREEN)

    def log_line(self, text: str) -> None:
        self.query_one("#logs", RichLog).write(text)

    def _set_state(self, label: str, color: str = GREEN) -> None:
        self.query_one("#state", Static).update(f"[{color}]● {escape(label)}[/]")

    def _set_input_prompt(self, placeholder: str, password: bool = False) -> None:
        inp = self.query_one("#command", Input)
        inp.placeholder = placeholder
        inp.password = password
        inp.focus()

    def _show_provider_menu(self, include_optional: bool = True) -> None:
        menu = self.query_one("#menu", OptionList)
        menu.clear_options()
        active = get_active_provider()
        statuses = get_all_stored_api_keys()
        providers = list(SUPPORTED_API_PROVIDERS) + (list(OPTIONAL_API_PROVIDERS) if include_optional else [])
        for idx, p in enumerate(providers, start=1):
            label = PROVIDER_LABELS.get(p, p)
            is_saved = bool(get_stored_api_key(p)) if p in OPTIONAL_API_PROVIDERS else statuses.get(p, False)
            badge = "saved" if is_saved else ("optional" if p in OPTIONAL_API_PROVIDERS else "missing")
            star = " (active)" if p == active else ""
            menu.add_option(Option(f"{idx}. {p:<11} {label:<22} [{badge}]{star}", id=f"provider:{p}"))
        menu.display = True
        menu.highlighted = 0

    def _show_apikeys_page(self, is_initial: bool = False) -> None:
        active = get_active_provider()
        statuses = get_all_stored_api_keys()
        heading = "Step 5: Select One API Key Provider to Set Up" if is_initial else "API Keys Manager"
        self.log_line(f"\n[b {GOLD}]{heading}[/]")
        self.log_line(f"  [{MUTED}]Stored locally in {escape(str(CONFIG_FILE))}[/]")
        providers = list(SUPPORTED_API_PROVIDERS) + ([] if is_initial else list(OPTIONAL_API_PROVIDERS))
        for idx, p in enumerate(providers, start=1):
            label = PROVIDER_LABELS.get(p, p)
            if p in OPTIONAL_API_PROVIDERS:
                is_saved = bool(get_stored_api_key(p))
                state_txt = f"[{GREEN}]saved[/]" if is_saved else f"[{MUTED}]optional[/]"
            else:
                is_saved = statuses.get(p, False)
                state_txt = f"[{GREEN}]saved[/]" if is_saved else f"[{RED}]missing[/]"
            active_tag = f" [{GOLD}]← active[/]" if p == active else ""
            self.log_line(f"  [{GOLD}]{idx}.[/] [b]{p:<11}[/] [{MUTED}]{label:<22}[/] {state_txt}{active_tag}")
        if is_initial:
            self.log_line(f"  [{MUTED}]Use ↑↓ + Enter or type 1-6 / provider name to choose one:[/]")
            self._set_input_prompt("Select provider (1-6 or name: gemini, groq, grok, openai, claude, openrouter)", password=False)
        else:
            self.log_line(f"  [{MUTED}]Use ↑↓ + Enter or type 1-7 / provider name to update (or 'done' / Esc to close):[/]")
            self._set_input_prompt("Select provider to update (1-7, name, or 'done')", password=False)
        self._show_provider_menu(include_optional=not is_initial)

    def _resolve_provider_choice(self, raw: str) -> str | None:
        cleaned = raw.strip().lower()
        if cleaned.startswith("provider:"):
            cleaned = cleaned.split(":", 1)[1]
        all_providers = list(SUPPORTED_API_PROVIDERS) + list(OPTIONAL_API_PROVIDERS)
        if cleaned.isdigit():
            idx = int(cleaned) - 1
            if 0 <= idx < len(all_providers):
                return all_providers[idx]
        if cleaned in all_providers:
            return cleaned
        return None

    def _check_and_start_setup(self, force_steps: list[str] | None = None) -> bool:
        """Start onboarding for any missing permission/Telegram/API key items."""
        missing = force_steps if force_steps is not None else get_missing_setup_steps()
        if not missing:
            self.setup_queue = []
            self.setup_step = None
            self.selected_provider = None
            self.query_one("#menu", OptionList).display = False
            active = get_active_provider() or "gemini"
            self._set_state("ready", GREEN)
            self._set_input_prompt("Enter a task, or / for commands", password=False)
            self.log_line(f"[{GREEN}]✓[/] Setup verified — permissions, Telegram & API key ({escape(active)}) loaded.")
            self.log_line(f"  [{MUTED}]Evidence: {escape(str(PERMISSION_FILE))}[/]")
            self.log_line(f"  [{MUTED}]Config:   {escape(str(CONFIG_FILE))}[/]")
            self._ensure_server_running()
            return False

        self.setup_queue = list(missing)
        self._set_state("setup required", GOLD)
        self._prompt_next_setup_step()
        return True

    def _show_telegram_instructions(self) -> None:
        if self._telegram_guide_shown:
            return
        self._telegram_guide_shown = True
        self.log_line(f"\n[b {GOLD}]Telegram Bot Setup (BotFather)[/]")
        self.log_line(f"  [{MUTED}]1. Open Telegram and search for @BotFather (https://t.me/BotFather)[/]")
        self.log_line(f"  [{MUTED}]2. Send /newbot[/]")
        self.log_line(f"  [{MUTED}]3. Enter a display name, such as Livin[/]")
        self.log_line(f"  [{MUTED}]4. Enter a unique username ending in bot, such as LivinAssistantBot[/]")
        self.log_line(f"  [{MUTED}]5. Copy the bot API token AND the bot URL (e.g. https://t.me/LivinAssistantBot)[/]")
        self.log_line(f"  [{GOLD}]Reference video:[/] {TELEGRAM_GUIDE_VIDEO}")

    def _prompt_next_setup_step(self) -> None:
        if not self.setup_queue:
            self._check_and_start_setup()
            return
        self.setup_step = self.setup_queue[0]
        if self.setup_step == "screen_permission":
            self.log_line(f"\n[b {GOLD}]Step 1: Screen Recording Permission[/]")
            self.log_line(f"  Livin needs permission to capture and read your screen to automate tasks.")
            self.log_line(f"  Your choice will be saved as evidence in [{MUTED}]{escape(str(PERMISSION_FILE))}[/].")
            self.log_line(f"  Type [{GREEN}]yes[/] to accept or [{RED}]no[/] to decline:")
            self._set_input_prompt("Type 'yes' or 'no' for screen recording permission", password=False)
        elif self.setup_step == "control_permission":
            self.log_line(f"\n[b {GOLD}]Step 2: Mouse & Keyboard Control Permission[/]")
            self.log_line(f"  Livin needs permission to control your mouse and keyboard to perform actions.")
            self.log_line(f"  Your choice will be saved as evidence in [{MUTED}]{escape(str(PERMISSION_FILE))}[/].")
            self.log_line(f"  Type [{GREEN}]yes[/] to accept or [{RED}]no[/] to decline:")
            self._set_input_prompt("Type 'yes' or 'no' for control permission", password=False)
        elif self.setup_step == "telegram_token":
            self._show_telegram_instructions()
            self.log_line(f"\n[b {GOLD}]Step 3: Paste Telegram Bot API Token[/]")
            self.log_line(f"  Copy the bot token sent by @BotFather and paste it below (input is hidden):")
            self._set_input_prompt("Paste Telegram bot API token from @BotFather", password=True)
        elif self.setup_step == "telegram_url":
            self._show_telegram_instructions()
            self.log_line(f"\n[b {GOLD}]Step 4: Paste Telegram Bot Connection URL[/]")
            self.log_line(f"  Example: [{MUTED}]https://t.me/LivinAssistantBot[/]")
            self._set_input_prompt("Paste https://t.me/YourBotUsername", password=False)
        elif self.setup_step == "api_key_setup":
            self._show_apikeys_page(is_initial=True)
        elif self.setup_step == "apikeys_select":
            self._show_apikeys_page(is_initial=False)
        elif self.setup_step == "apikeys_enter":
            prov = self.selected_provider or "gemini"
            label = PROVIDER_LABELS.get(prov, prov)
            self.log_line(f"\n[b {GOLD}]Enter API Key for {escape(label)} ({escape(prov)})[/]")
            self.log_line(f"  Saved locally in [{MUTED}]{escape(str(CONFIG_FILE))}[/] (input is hidden):")
            self._set_input_prompt(f"Paste your {label} API key (hidden)", password=True)

    def _handle_setup_input(self, value: str) -> None:
        if value.lower() in ("/exit", "/quit"):
            self.exit()
            return
        step = self.setup_step
        if step == "screen_permission":
            ans = value.strip().lower()
            if ans in ("y", "yes", "accept", "allow"):
                save_screen_permission(True, method="tui")
                self.log_line(f"[{GREEN}]✓[/] Screen recording permission granted & saved.")
                self.setup_queue.pop(0)
                self._prompt_next_setup_step()
            elif ans in ("n", "no", "deny", "decline"):
                save_screen_permission(False, method="tui")
                self.log_line(f"[{RED}]✗[/] Screen recording permission denied (saved as evidence).")
                self.log_line(f"  [{MUTED}]Livin cannot continue until you accept. Type 'yes' to accept or '/exit' to quit.[/]")
            else:
                self.log_line(f"[{GOLD}]![/] Please type [b]yes[/] or [b]no[/].")
        elif step == "control_permission":
            ans = value.strip().lower()
            if ans in ("y", "yes", "accept", "allow"):
                save_control_permission(True, method="tui")
                self.log_line(f"[{GREEN}]✓[/] Mouse & keyboard control permission granted & saved.")
                self.setup_queue.pop(0)
                self._prompt_next_setup_step()
            elif ans in ("n", "no", "deny", "decline"):
                save_control_permission(False, method="tui")
                self.log_line(f"[{RED}]✗[/] Control permission denied (saved as evidence).")
                self.log_line(f"  [{MUTED}]Livin cannot continue until you accept. Type 'yes' to accept or '/exit' to quit.[/]")
            else:
                self.log_line(f"[{GOLD}]![/] Please type [b]yes[/] or [b]no[/].")
        elif step == "telegram_token":
            token = value.strip()
            if not token or ":" not in token:
                self.log_line(f"[{RED}]✗[/] Invalid bot token. It should look like [b]123456789:ABCdef...[/]. Paste again:")
                return
            try:
                save_telegram_config(token=token)
                self.log_line(f"[{GREEN}]✓[/] Telegram bot API token saved securely.")
                self.setup_queue.pop(0)
                self._prompt_next_setup_step()
            except ValueError as exc:
                self.log_line(f"[{RED}]✗[/] {escape(str(exc))}")
        elif step == "telegram_url":
            if not is_valid_telegram_url(value):
                self.log_line(f"[{RED}]✗[/] Invalid URL. Expected format: [b]https://t.me/YourBotUsername[/]. Paste again:")
                return
            try:
                norm_url = normalize_telegram_url(value)
                save_telegram_config(url=norm_url)
                self.log_line(f"[{GREEN}]✓[/] Telegram connection URL saved: {escape(norm_url)}")
                self.setup_queue.pop(0)
                self._prompt_next_setup_step()
            except ValueError as exc:
                self.log_line(f"[{RED}]✗[/] {escape(str(exc))}")
        elif step in ("api_key_setup", "apikeys_select"):
            if step == "apikeys_select" and value.strip().lower() in ("done", "back", "cancel", "exit"):
                self.setup_queue = []
                self._check_and_start_setup()
                return
            chosen = self._resolve_provider_choice(value)
            if not chosen:
                self.log_line(f"[{RED}]✗[/] Invalid choice. Pick 1-6 or one of: {', '.join(SUPPORTED_API_PROVIDERS)}.")
                return
            self.selected_provider = chosen
            self.query_one("#menu", OptionList).display = False
            self.setup_queue[0] = "apikeys_enter"
            self._prompt_next_setup_step()
        elif step == "apikeys_enter":
            key = value.strip()
            if key.lower() in ("back", "cancel"):
                self.setup_queue[0] = "apikeys_select" if get_all_stored_api_keys() and any(get_all_stored_api_keys().values()) else "api_key_setup"
                self._prompt_next_setup_step()
                return
            if not key:
                self.log_line(f"[{RED}]✗[/] API key cannot be empty. Paste the key (or type 'back'):")
                return
            prov = self.selected_provider or "gemini"
            save_api_key(prov, key)
            if prov in OPTIONAL_API_PROVIDERS:
                self.log_line(f"[{GREEN}]✓[/] {escape(PROVIDER_LABELS.get(prov, prov))} key saved locally.")
            else:
                self.log_line(f"[{GREEN}]✓[/] {escape(PROVIDER_LABELS.get(prov, prov))} API key saved & set as active provider.")
            self.selected_provider = None
            self.setup_queue.pop(0)
            self._prompt_next_setup_step()

    def _print_status(self) -> None:
        self.log_line(f"  Screen permission:  [{GREEN if has_screen_permission() else RED}]{'granted' if has_screen_permission() else 'missing'}[/]")
        self.log_line(f"  Control permission: [{GREEN if has_control_permission() else RED}]{'granted' if has_control_permission() else 'missing'}[/]")
        tg_url = get_telegram_url()
        tg_tok = get_telegram_token()
        self.log_line(f"  Telegram token:     [{GREEN if tg_tok else RED}]{'saved' if tg_tok else 'missing'}[/]")
        self.log_line(f"  Telegram URL:       [{GREEN if tg_url else RED}]{escape(tg_url) if tg_url else 'missing'}[/]")
        alive = self._is_server_alive()
        self.log_line(f"  Backend server:     [{GREEN if alive else RED}]{'running' if alive else 'stopped'}[/] ({SERVER_URL})")
        tg_state = "off (type /teleConnect)"
        if alive:
            try:
                tg_info = requests.get(f"{SERVER_URL}/api/telegram/status", timeout=2).json()
                tg_state = f"running (pid={tg_info.get('pid')})" if tg_info.get("running") else "off (type /teleConnect)"
            except Exception:
                tg_state = "unknown"
        tg_color = GREEN if tg_state.startswith("running") else MUTED
        self.log_line(f"  Telegram bot:       [{tg_color}]{escape(tg_state)}[/]")
        active = get_active_provider()
        self.log_line(f"  Active provider:    [{GOLD}]{escape(active) if active else 'none'}[/]")
        for p, is_saved in get_all_stored_api_keys().items():
            mark = f" [{GOLD}](active)[/]" if p == active else ""
            self.log_line(f"    {p:<12} [{GREEN if is_saved else MUTED}]{'saved' if is_saved else 'not set'}[/]{mark}")
        serper_saved = bool(get_stored_api_key("serper"))
        self.log_line(f"    {'serper':<12} [{GREEN if serper_saved else MUTED}]{'saved' if serper_saved else 'optional (not set)'}[/]")

    def on_input_changed(self, event: Input.Changed) -> None:
        if self.setup_step in ("api_key_setup", "apikeys_select"):
            return
        menu = self.query_one("#menu", OptionList)
        menu.clear_options()
        if self.setup_step is not None:
            menu.display = False
            return
        matches = [c for c in COMMANDS if c.startswith(event.value)] if event.value.startswith("/") else []
        menu.add_options(Option(f"{c:<10}{COMMANDS[c]}", id=c) for c in matches)
        menu.display = bool(matches)
        if matches:
            menu.highlighted = 0

    def on_key(self, event) -> None:
        menu = self.query_one("#menu", OptionList)
        if not menu.display:
            return
        if event.key == "up":
            menu.action_cursor_up()
        elif event.key == "down":
            menu.action_cursor_down()
        elif event.key == "escape":
            if self.setup_step == "apikeys_select":
                self.setup_queue = []
                self._check_and_start_setup()
            else:
                menu.display = False
        else:
            return
        event.stop()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        command = event.value.strip()
        menu = self.query_one("#menu", OptionList)
        if menu.display and menu.highlighted is not None and (not command or self.setup_step is None):
            command = menu.get_option_at_index(menu.highlighted).id
        event.input.value = ""
        if not command:
            return
        if self.setup_step is not None:
            self._handle_setup_input(command)
            return
        menu.display = False
        self.run_command(command)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.query_one("#command", Input).value = ""
        if self.setup_step in ("api_key_setup", "apikeys_select"):
            self._handle_setup_input(event.option.id)
            return
        self.run_command(event.option.id)

    def _start_telegram_poller(self) -> None:
        if self._tg_poller_started:
            return
        self._tg_poller_started = True
        threading.Thread(target=self._poll_telegram_messages, daemon=True).start()

    def _poll_telegram_messages(self) -> None:
        while self.is_running:
            try:
                resp = requests.get(
                    f"{SERVER_URL}/api/telegram/messages",
                    params={"since": self._last_tg_msg_id},
                    timeout=3,
                )
                if resp.ok:
                    for item in resp.json().get("messages", []):
                        mid = int(item.get("id", 0))
                        if mid > self._last_tg_msg_id:
                            self._last_tg_msg_id = mid
                        chat_id = item.get("chatId", "?")
                        text = str(item.get("text") or "")
                        self.call_from_thread(
                            self.log_line,
                            f"\n[{GOLD}]📨 [Telegram {escape(str(chat_id))}][/] {escape(text)}",
                        )
            except Exception:
                pass
            time.sleep(1.0)

    def _connect_telegram(self) -> None:
        self._ensure_server_running()
        self._start_telegram_poller()
        self.log_line(f"[{GOLD}]…[/] Connecting Telegram bot...")
        def _worker():
            for _ in range(30):
                if self._is_server_alive():
                    break
                time.sleep(0.3)
            if not self._is_server_alive():
                self.call_from_thread(self.log_line, f"[{RED}]✗[/] Backend server is not reachable at {SERVER_URL}.")
                return
            try:
                res = requests.post(f"{SERVER_URL}/api/telegram/start", timeout=10).json()
                if res.get("ok"):
                    self.call_from_thread(
                        self.log_line,
                        f"[{GREEN}]✓[/] Telegram bot connected & polling (pid={res.get('pid')}).",
                    )
                else:
                    self.call_from_thread(
                        self.log_line,
                        f"[{RED}]✗[/] Telegram bot failed to start: {escape(str(res.get('error')))}",
                    )
            except Exception as exc:
                self.call_from_thread(self.log_line, f"[{RED}]✗[/] /teleConnect error: {escape(str(exc))}")
        threading.Thread(target=_worker, daemon=True).start()

    def run_command(self, command: str) -> None:
        if command == "/exit":
            self._stop_server()
            self.exit()
            return
        if command == "/new":
            self.query_one("#logs", RichLog).clear()
            self.convo_id = None
            return
        if command == "/stop":
            if getattr(self, "_direct_stop_event", None) is not None:
                self._direct_stop_event.set()
            try:
                res = _LOCAL_HTTP.post(f"{SERVER_URL}/api/runs/stop-all", timeout=5)
                if res.ok:
                    ids = res.json().get("stoppedRunIds", [])
                    self.active_run_id = None
                    self.log_line(f"[{GREEN}]✓[/] Stopped all tasks ({len(ids)} cancelled).")
                else:
                    self.log_line(f"[{RED}]✗[/] Could not stop tasks (HTTP {res.status_code}).")
            except Exception as exc:
                self.log_line(f"[{RED}]✗[/] Could not reach server to stop tasks: {escape(str(exc))}")
            return
        if get_missing_setup_steps():
            self._check_and_start_setup()
            return
        self.log_line(f"\n[{GOLD}]❯[/] {escape(command)}")
        if command == "/help":
            for name, what in COMMANDS.items():
                self.log_line(f"  [{GOLD}]{name:<13}[/][{MUTED}]{what}[/]")
        elif command == "/apikeys":
            self._check_and_start_setup(force_steps=["apikeys_select"])
        elif command == "/teleConnect":
            self._connect_telegram()
        elif command == "/status":
            self._print_status()
        elif command == "/pair":
            self._telegram_guide_shown = False
            self._check_and_start_setup(force_steps=["telegram_token", "telegram_url"])
        elif command.startswith("/"):
            self.log_line("Unknown command. Type /help to see the list.")
        else:
            self._submit_task_to_llm(command)


if __name__ == "__main__":
    LivinApp().run()