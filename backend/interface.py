from rich.markup import escape
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical
from textual.widgets import Input, OptionList, RichLog, Static
from textual.widgets.option_list import Option

GOLD, MUTED, GREEN = "#F2CB4E", "#A8A08A", "#9CCB7A"

COMMANDS = {
    "/help": "show all commands",
    "/status": "check the agent",
    "/pair": "pair with Telegram",
    "/new": "clear the screen",
    "/exit": "quit",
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

    def compose(self) -> ComposeResult:
        with Vertical(id="window"):
            with Horizontal(id="titlebar"):
                yield Static(f"[b {GOLD}]◆ LIVIN AGENT[/]")
                yield Static("Windows Automation Agent", id="path")
                yield Static("● ready", id="state")
            yield RichLog(id="logs", markup=True, wrap=True)
            yield OptionList(id="menu")
            yield Input(placeholder="Enter a task, or / for commands", id="command")
            yield Static("↑↓ move · enter select · esc close · ctrl+q quit", id="statusbar")

    def on_mount(self) -> None:
        self.log_line(f"[{GREEN}]✓[/] Agent ready")
        self.query_one("#menu", OptionList).can_focus = False
        self.query_one("#command", Input).focus()

    def log_line(self, text: str) -> None:
        self.query_one("#logs", RichLog).write(text)

    def on_input_changed(self, event: Input.Changed) -> None:
        menu = self.query_one("#menu", OptionList)
        menu.clear_options()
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
            menu.display = False
        else:
            return
        event.stop()

    def on_input_submitted(self, event: Input.Submitted) -> None:
        command = event.value.strip()
        menu = self.query_one("#menu", OptionList)
        if menu.display and menu.highlighted is not None:
            command = menu.get_option_at_index(menu.highlighted).id
        event.input.value = ""
        menu.display = False
        if command:
            self.run_command(command)

    def on_option_list_option_selected(self, event: OptionList.OptionSelected) -> None:
        self.query_one("#command", Input).value = ""
        self.run_command(event.option.id)

    def run_command(self, command: str) -> None:
        if command == "/exit":
            self.exit()
            return
        if command == "/new":
            self.query_one("#logs", RichLog).clear()
            return
        self.log_line(f"\n[{GOLD}]❯[/] {escape(command)}")
        if command == "/help":
            for name, what in COMMANDS.items():
                self.log_line(f"  [{GOLD}]{name:<10}[/][{MUTED}]{what}[/]")
        elif command == "/status":
            self.log_line(f"[{GREEN}]✓[/] Agent ready")
        elif command == "/pair":
            self.log_line(f"[{GOLD}]…[/] Starting Telegram pairing")
        elif command.startswith("/"):
            self.log_line("Unknown command. Type /help to see the list.")
        else:
            self.log_line(f"[{GREEN}]✓[/] Task received: {escape(command)}")


if __name__ == "__main__":
    LivinApp().run()