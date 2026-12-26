"""Livin Textual TUI for Linux (simple single-request flow, no manual threading, no locks)."""

from __future__ import annotations

import display_fix  # noqa: F401
import atexit
import platform
import subprocess

from rich.markup import escape
from textual import work
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Input, OptionList, RichLog, Static
from textual.widgets.option_list import Option

from interface_commands import COMMAND_HANDLERS, COMMANDS, GOLD, GREEN, MUTED, RED
from setup_store import (
    CONFIG_FILE,
    PERMISSION_FILE,
    SUPPORTED_API_PROVIDERS,
    get_active_provider,
    get_all_stored_api_keys,
    get_missing_setup_steps,
    get_stored_api_key,
    is_valid_telegram_url,
    normalize_telegram_url,
    save_api_key,
    save_control_permission,
    save_screen_permission,
    save_telegram_config,
)

TELEGRAM_GUIDE_VIDEO = "https://www.youtube.com/watch?v=DRilJ2Xj_9U"
OPTIONAL_API_PROVIDERS = ("serper",)
PROVIDER_LABELS = {
    "gemini": "Google Gemini",
    "groq": "Groq",
    "grok": "xAI Grok",
    "openai": "OpenAI",
    "claude": "Anthropic Claude",
    "openrouter": "OpenRouter",
    "serper": "Serper.dev (optional)",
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
    #thinking { display: none; height: 1; background: #1A1813; color: #F2CB4E; padding: 0 2; }
    #command { margin: 0 2; background: #121110; border: round #F2CB4E; }
    #statusbar { height: 1; background: #1A1813; color: #A8A08A; padding: 0 2; }
    """

    def __init__(self) -> None:
        super().__init__()
        self.setup_queue: list[str] = []
        self.setup_step: str | None = None
        self.selected_provider: str | None = None
        self._telegram_guide_shown = False
        self.telegram_proc: subprocess.Popen | None = None
        self.stop_event = None
        self.is_busy = False
        atexit.register(self._stop_telegram_proc)

    def compose(self) -> ComposeResult:
        with Vertical(id="window"):
            with Horizontal(id="titlebar"):
                yield Static(f"[b {GOLD}]◆ LIVIN AGENT[/]")
                yield Static(f"{platform.system()} Automation Agent", id="path")
                yield Static("● setup", id="state")
            yield RichLog(id="logs", markup=True, wrap=True)
            yield OptionList(id="menu")
            yield Static("", id="thinking")
            yield Input(placeholder="Enter a task, or / for commands", id="command")
            yield Static("↑↓ move · enter select · esc close · ctrl+q quit", id="statusbar")

    def on_mount(self) -> None:
        self.query_one("#menu", OptionList).can_focus = False
        self.query_one("#command", Input).focus()
        self._check_and_start_setup()

    def on_unmount(self) -> None:
        self._stop_telegram_proc()

    def _stop_telegram_proc(self) -> None:
        proc = self.telegram_proc
        self.telegram_proc = None
        if proc is None or proc.poll() is not None:
            return
        try:
            proc.terminate()
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
        except Exception:
            pass

    def log_line(self, text: str) -> None:
        self.query_one("#logs", RichLog).write(text)

    def _set_state(self, label: str, color: str = GREEN) -> None:
        self.query_one("#state", Static).update(f"[{color}]● {escape(label)}[/]")

    def _set_thinking(self, text: str | None) -> None:
        bar = self.query_one("#thinking", Static)
        if text:
            short = " ".join(str(text).split())
            if len(short) > 100:
                short = short[:97].rstrip() + "..."
            bar.update(f"[{GOLD}]◐[/] [{MUTED}]Thinking:[/] {escape(short)}")
            bar.display = True
        else:
            bar.update("")
            bar.display = False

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
            self._set_input_prompt("Select provider (1-6 or name)", password=False)
        else:
            self.log_line(f"  [{MUTED}]Use ↑↓ + Enter or type 1-7 / provider name to update (or 'done' / Esc):[/]")
            self._set_input_prompt("Select provider (1-7, name, or 'done')", password=False)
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
        return cleaned if cleaned in all_providers else None

    def _check_and_start_setup(self, force_steps: list[str] | None = None) -> bool:
        missing = force_steps if force_steps is not None else get_missing_setup_steps()
        if not missing:
            self.setup_queue = []
            self.setup_step = None
            self.selected_provider = None
            self.query_one("#menu", OptionList).display = False
            active = get_active_provider() or "gemini"
            self._set_state("ready", GREEN)
            self._set_input_prompt("Enter a task, or / for commands", password=False)
            self.log_line(f"[{GREEN}]✓[/] Ready — active provider: {escape(active)}. Type /help for commands.")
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
        self.log_line(f"  [{MUTED}]1. Open Telegram -> @BotFather (https://t.me/BotFather)[/]")
        self.log_line(f"  [{MUTED}]2. Send /newbot -> set display name & username ending in bot[/]")
        self.log_line(f"  [{MUTED}]3. Copy the Bot API Token & URL (e.g. https://t.me/LivinAssistantBot)[/]")
        self.log_line(f"  [{GOLD}]Reference video:[/] {TELEGRAM_GUIDE_VIDEO}")

    def _prompt_next_setup_step(self) -> None:
        if not self.setup_queue:
            self._check_and_start_setup()
            return
        self.setup_step = self.setup_queue[0]
        if self.setup_step == "screen_permission":
            self.log_line(f"\n[b {GOLD}]Step 1: Screen Recording Permission[/]")
            self.log_line(f"  Saved as evidence in [{MUTED}]{escape(str(PERMISSION_FILE))}[/]. Type [b]yes[/] or [b]no[/]:")
            self._set_input_prompt("Type 'yes' or 'no' for screen recording permission", password=False)
        elif self.setup_step == "control_permission":
            self.log_line(f"\n[b {GOLD}]Step 2: Mouse & Keyboard Control Permission[/]")
            self.log_line(f"  Saved as evidence in [{MUTED}]{escape(str(PERMISSION_FILE))}[/]. Type [b]yes[/] or [b]no[/]:")
            self._set_input_prompt("Type 'yes' or 'no' for control permission", password=False)
        elif self.setup_step == "telegram_token":
            self._show_telegram_instructions()
            self.log_line(f"\n[b {GOLD}]Step 3: Paste Telegram Bot API Token[/] (hidden)")
            self._set_input_prompt("Paste Telegram bot API token", password=True)
        elif self.setup_step == "telegram_url":
            self._show_telegram_instructions()
            self.log_line(f"\n[b {GOLD}]Step 4: Paste Telegram Bot URL[/] (e.g. https://t.me/LivinAssistantBot)")
            self._set_input_prompt("Paste https://t.me/YourBotUsername", password=False)
        elif self.setup_step == "api_key_setup":
            self._show_apikeys_page(is_initial=True)
        elif self.setup_step == "apikeys_select":
            self._show_apikeys_page(is_initial=False)
        elif self.setup_step == "apikeys_enter":
            prov = self.selected_provider or "gemini"
            label = PROVIDER_LABELS.get(prov, prov)
            self.log_line(f"\n[b {GOLD}]Enter API Key for {escape(label)}[/] (hidden)")
            self._set_input_prompt(f"Paste your {label} API key", password=True)

    def _handle_setup_input(self, value: str) -> None:
        if value.lower() in ("/exit", "/quit"):
            COMMAND_HANDLERS["/exit"](self)
            return
        step = self.setup_step
        if step == "screen_permission":
            ans = value.strip().lower()
            if ans in ("y", "yes", "accept", "allow"):
                save_screen_permission(True, method="tui")
                self.log_line(f"[{GREEN}]✓[/] Screen recording permission saved.")
                self.setup_queue.pop(0)
                self._prompt_next_setup_step()
            elif ans in ("n", "no", "deny", "decline"):
                save_screen_permission(False, method="tui")
                self.log_line(f"[{RED}]✗[/] Permission denied. Type 'yes' to accept or '/exit' to quit.")
            else:
                self.log_line(f"[{GOLD}]![/] Please type [b]yes[/] or [b]no[/].")
        elif step == "control_permission":
            ans = value.strip().lower()
            if ans in ("y", "yes", "accept", "allow"):
                save_control_permission(True, method="tui")
                self.log_line(f"[{GREEN}]✓[/] Control permission saved.")
                self.setup_queue.pop(0)
                self._prompt_next_setup_step()
            elif ans in ("n", "no", "deny", "decline"):
                save_control_permission(False, method="tui")
                self.log_line(f"[{RED}]✗[/] Permission denied. Type 'yes' to accept or '/exit' to quit.")
            else:
                self.log_line(f"[{GOLD}]![/] Please type [b]yes[/] or [b]no[/].")
        elif step == "telegram_token":
            token = value.strip()
            if not token or ":" not in token:
                self.log_line(f"[{RED}]✗[/] Invalid bot token. Paste again:")
                return
            save_telegram_config(token=token)
            self.log_line(f"[{GREEN}]✓[/] Telegram bot token saved.")
            self.setup_queue.pop(0)
            self._prompt_next_setup_step()
        elif step == "telegram_url":
            if not is_valid_telegram_url(value):
                self.log_line(f"[{RED}]✗[/] Invalid URL. Use https://t.me/YourBotUsername:")
                return
            norm_url = normalize_telegram_url(value)
            save_telegram_config(url=norm_url)
            self.log_line(f"[{GREEN}]✓[/] Telegram URL saved: {escape(norm_url)}")
            self.setup_queue.pop(0)
            self._prompt_next_setup_step()
        elif step in ("api_key_setup", "apikeys_select"):
            if step == "apikeys_select" and value.strip().lower() in ("done", "back", "cancel", "exit"):
                self.setup_queue = []
                self._check_and_start_setup()
                return
            chosen = self._resolve_provider_choice(value)
            if not chosen:
                self.log_line(f"[{RED}]✗[/] Invalid choice.")
                return
            self.selected_provider = chosen
            self.query_one("#menu", OptionList).display = False
            self.setup_queue[0] = "apikeys_enter"
            self._prompt_next_setup_step()
        elif step == "apikeys_enter":
            key = value.strip()
            if key.lower() in ("back", "cancel"):
                self.setup_queue[0] = "apikeys_select" if any(get_all_stored_api_keys().values()) else "api_key_setup"
                self._prompt_next_setup_step()
                return
            if not key:
                self.log_line(f"[{RED}]✗[/] API key cannot be empty.")
                return
            prov = self.selected_provider or "gemini"
            save_api_key(prov, key)
            label = PROVIDER_LABELS.get(prov, prov)
            self.log_line(f"[{GREEN}]✓[/] {escape(label)} key saved.")
            self.selected_provider = None
            self.setup_queue.pop(0)
            self._prompt_next_setup_step()

    def _run_single_task(self, task: str) -> None:
        """Clear UI immediately and run ONE request at a time via Textual worker."""
        if self.is_busy:
            self.log_line(f"[{GOLD}]![/] A task is already running. Finish it or type /stop first.")
            return
        import threading

        self.stop_event = threading.Event()
        self.is_busy = True
        self._set_state("running", GOLD)
        self._set_thinking("Sending to LLM...")
        self.log_line(f"  [{MUTED}]You sent:[/] {escape(task)}")
        self._execute_task_worker(task)

    @work(thread=True)
    def _execute_task_worker(self, task: str) -> None:
        from server import run_task

        provider = get_active_provider() or "gemini"

        def on_step(step_text: str) -> None:
            self.call_from_thread(self._set_thinking, step_text)

        def on_update(info: dict) -> None:
            cycle = info.get("cycle", "?")
            reason = str(info.get("reason") or info.get("step") or "").strip()
            self.call_from_thread(self.log_line, f"\n  [{GOLD}]Step {cycle} · Thinking:[/] {escape(reason)}")
            actions = info.get("actions") or []
            for idx, res in enumerate(info.get("results") or []):
                tool_name = str(res.get("tool") or "tool")
                args = (actions[idx].get("arguments") if idx < len(actions) else {}) or {}
                coord = f" ({args.get('x')}, {args.get('y')})" if "x" in args and "y" in args else ""
                if res.get("status") == "success":
                    self.call_from_thread(self.log_line, f"    [{GREEN}]✓[/] {escape(tool_name + coord)} — ok")
                else:
                    err = str(res.get("error") or "failed")
                    self.call_from_thread(self.log_line, f"    [{RED}]✗[/] {escape(tool_name + coord)} — {escape(err)}")

        try:
            outcome = run_task(
                message=task,
                provider=provider,
                max_cycles=1000,
                on_step=on_step,
                on_update=on_update,
                stop_event=self.stop_event,
            )
            status = (outcome or {}).get("status", "completed")
            msg = str((outcome or {}).get("message") or "").strip()
            if status == "completed":
                self.call_from_thread(self.log_line, f"\n[{GREEN}]✓ Done:[/] {escape(msg or 'Task completed.')}")
            elif status == "stopped":
                self.call_from_thread(self.log_line, f"\n[{GOLD}]■ Stopped:[/] {escape(msg or 'Task stopped.')}")
            else:
                self.call_from_thread(self.log_line, f"\n[{RED}]✗ Failed:[/] {escape(msg or status)}")
        except Exception as exc:
            self.call_from_thread(self.log_line, f"\n[{RED}]✗ Error:[/] {escape(str(exc))}")
        finally:
            self.is_busy = False
            self.call_from_thread(self._set_thinking, None)
            self.call_from_thread(self._set_state, "ready", GREEN)

    def on_input_changed(self, event: Input.Changed) -> None:
        if self.setup_step in ("api_key_setup", "apikeys_select"):
            return
        menu = self.query_one("#menu", OptionList)
        menu.clear_options()
        if self.setup_step is not None:
            menu.display = False
            return
        matches = [c for c in COMMANDS if c.startswith(event.value)] if event.value.startswith("/") else []
        menu.add_options(Option(f"{c:<13}{COMMANDS[c]}", id=c) for c in matches)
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

    def run_command(self, command: str) -> None:
        handler = COMMAND_HANDLERS.get(command)
        if handler is not None:
            self.log_line(f"\n[{GOLD}]❯[/] {escape(command)}")
            handler(self)
            return
        if get_missing_setup_steps():
            self._check_and_start_setup()
            return
        self.log_line(f"\n[{GOLD}]❯[/] {escape(command)}")
        if command.startswith("/"):
            self.log_line(f"[{MUTED}]Unknown command. Type /help to see the list.[/]")
            return
        self._run_single_task(command)


if __name__ == "__main__":
    LivinApp().run()
