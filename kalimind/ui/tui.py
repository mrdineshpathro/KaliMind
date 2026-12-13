"""Optional Textual-based advanced terminal interface."""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Any, ClassVar

from kalimind.ui.console import Console

if TYPE_CHECKING:
    from textual.app import ComposeResult
else:
    try:  # Textual is optional; annotations are deferred but keep the symbol resolvable.
        from textual.app import ComposeResult
    except Exception:  # pragma: no cover - Textual not installed
        ComposeResult = Any


class TUIUnavailable(RuntimeError):
    """Raised when Textual is not installed."""


def _require_textual():
    try:
        from textual.app import App, ComposeResult
        from textual.binding import Binding
        from textual.containers import Container, Horizontal, ScrollableContainer, Vertical
        from textual.message import Message
        from textual.screen import Screen
        from textual.widgets import Button, DataTable, Footer, Header, Input, Label, RichLog, Static
    except ImportError as exc:  # pragma: no cover - depends on optional extra
        raise TUIUnavailable(
            "The advanced TUI requires the optional Textual dependency. Install it with `pip install kalimind-ai[tui]`."
        ) from exc
    return dict(
        App=App,
        ComposeResult=ComposeResult,
        Binding=Binding,
        Container=Container,
        Horizontal=Horizontal,
        ScrollableContainer=ScrollableContainer,
        Vertical=Vertical,
        Screen=Screen,
        Button=Button,
        DataTable=DataTable,
        Footer=Footer,
        Header=Header,
        Input=Input,
        Label=Label,
        RichLog=RichLog,
        Static=Static,
        message=Message,
    )


class KaliMindTUI:
    """Textual application shell. Construction is separated from running so tests can instantiate it."""

    def __init__(self, runtime: Any) -> None:
        self.runtime = runtime
        self.console = getattr(runtime, "console", Console())
        self._textual = _require_textual()

    def build_app(self):
        textual = self._textual
        App = textual["App"]
        Binding = textual["Binding"]
        Screen = textual["Screen"]
        Header = textual["Header"]
        Footer = textual["Footer"]
        Input = textual["Input"]
        RichLog = textual["RichLog"]
        DataTable = textual["DataTable"]
        Static = textual["Static"]

        class ChatScreen(Screen):  # type: ignore[misc,valid-type]
            BINDINGS: ClassVar[list] = [
                Binding("ctrl+q", "app.quit", "Quit"),
                Binding("ctrl+s", "app.system", "System"),
                Binding("ctrl+t", "app.tools", "Tools"),
                Binding("ctrl+m", "app.models", "Models"),
                Binding("ctrl+p", "app.memory", "Memory"),
                Binding("ctrl+a", "app.audit", "Audit"),
            ]

            def compose(self):
                yield Header()
                yield RichLog(id="chat-log", markup=True, wrap=True)
                yield Input(placeholder="Ask KaliMind anything, or type /help", id="chat-input")

            def on_mount(self):
                self.query_one("#chat-input", Input).focus()
                self._append("system", "KaliMind AI TUI. Approvals for privileged operations are available in the CLI; this interface stays read-only unless you explicitly approve in the terminal.")

            def _append(self, speaker: str, text: str) -> None:
                log = self.query_one("#chat-log", RichLog)
                log.write(f"{speaker}: {text}")

            def on_input_submitted(self, event: Any) -> None:
                text = (event.value or "").strip()
                if not text:
                    return
                self.query_one("#chat-input", Input).clear()
                self._append("you", text)
                if text.startswith("/"):
                    lowered = text.lower()
                    if lowered in {"/exit", "/quit"}:
                        self.app.exit()
                    elif lowered == "/help":
                        self._append("system", "/help /status /system /tools /models /memory /audit /exit")
                    elif lowered == "/status":
                        self.app.refresh_status()
                    elif lowered == "/system":
                        self.app.switch_screen("system")
                    elif lowered == "/tools":
                        self.app.switch_screen("tools")
                    elif lowered == "/models":
                        self.app.switch_screen("models")
                    elif lowered == "/memory":
                        self.app.switch_screen("memory")
                    elif lowered == "/audit":
                        self.app.switch_screen("audit")
                    else:
                        self._append("system", "Unknown command. Type /help.")
                    return
                response = self.app.agent.respond(text, mode=self.app.mode)
                self._append("assistant", response.text)
                if response.report is not None:
                    self._append("system", f"Task {response.report.task_id}: {response.report.status}")
                    for step in response.report.steps:
                        self._append("system", f"  [{step.status}] {step.title} (exit {step.exit_code})")

        class KeyValueScreen(Screen):  # type: ignore[misc,valid-type]
            def __init__(self, title: str, headers: list[str], rows_factory) -> None:
                super().__init__()
                self.screen_title = title
                self.headers = headers
                self.rows_factory = rows_factory

            def compose(self):
                yield Header()
                yield Static(self.screen_title, id="title")
                yield DataTable(id="table", cursor_type="row")
                yield Footer()

            def on_mount(self):
                table = self.query_one("#table", DataTable)
                table.add_columns(*self.headers)
                try:
                    rows = self.rows_factory()
                except Exception as exc:
                    rows = [["error", str(exc)]]
                for row in rows:
                    table.add_row(*[str(cell) for cell in row])

        class KaliMindApp(App):  # type: ignore[misc,valid-type]
            CSS = """
            Screen { background: $surface; }
            #title { padding: 1 2; color: $text; text-style: bold; }
            DataTable { height: 1fr; }
            """
            BINDINGS: ClassVar[list] = [
                Binding("ctrl+q", "quit", "Quit"),
                Binding("ctrl+s", "system", "System"),
                Binding("ctrl+t", "tools", "Tools"),
                Binding("ctrl+m", "models", "Models"),
                Binding("ctrl+p", "memory", "Memory"),
                Binding("ctrl+a", "audit", "Audit"),
            ]

            def __init__(self, runtime: Any) -> None:
                super().__init__()
                self.runtime = runtime
                self.agent = getattr(runtime, "agent", None)
                self.mode = runtime.config.get("execution", {}).get("mode", "interactive")

            def compose(self) -> ComposeResult:
                yield Header()
                yield ChatScreen()
                yield Footer()

            def on_mount(self) -> None:
                self.switch_screen("chat")

            def action_system(self) -> None:
                self.switch_screen("system")

            def action_tools(self) -> None:
                self.switch_screen("tools")

            def action_models(self) -> None:
                self.switch_screen("models")

            def action_memory(self) -> None:
                self.switch_screen("memory")

            def action_audit(self) -> None:
                self.switch_screen("audit")

            def refresh_status(self) -> None:
                info = self.runtime.system_info
                self.notify(
                    f"{info.os.pretty_name or info.os.name} | {info.cpu.cores} cores | "
                    f"{info.memory.total_bytes / (1024 ** 3):.1f} GiB RAM | "
                    f"GPU: {info.gpu.name if info.gpu.present else 'none'}"
                )

            def _rows_for(self, name: str) -> list:
                runtime = self.runtime
                if name == "system":
                    info = runtime.system_info
                    return [
                        ["Distribution", info.os.pretty_name or info.os.name],
                        ["Version", info.os.version or "unknown"],
                        ["Kernel", info.os.kernel],
                        ["Architecture", info.os.architecture],
                        ["CPU", info.cpu.model],
                        ["Cores", str(info.cpu.cores)],
                        ["Memory", f"{info.memory.total_bytes / (1024 ** 3):.1f} GiB"],
                        ["Memory used", f"{info.memory.used_percent:.1f}%"],
                        ["GPU", info.gpu.name if info.gpu.present else "none detected"],
                        ["Driver", info.gpu.driver_version or "n/a"],
                        ["Hostname", info.hostname],
                    ]
                if name == "tools":
                    registry = runtime.registry
                    return [
                        [tool.name, tool.category, "adapter" if tool.adapter is not None else "documentation-only"]
                        for tool in registry.list_tools()
                    ]
                if name == "models":
                    return [
                        [model.name, model.backend, f"{model.size_gb:.2f} GiB" if model.size_gb is not None else "-"]
                        for model in runtime.models.discover()
                    ]
                if name == "memory":
                    if runtime.memory is None:
                        return [["status", "unavailable"]]
                    return [
                        [record.memory_id, record.category, f"{record.confidence:.2f}", record.title]
                        for record in runtime.memory.list_memories(limit=50)
                    ]
                if name == "audit":
                    if runtime.audit is None:
                        return [["status", "unavailable"]]
                    return [
                        [entry.get("timestamp", ""), entry.get("event", ""), json.dumps({k: v for k, v in entry.items() if k not in {"timestamp", "event", "pid"}}, default=str)[:160]]
                        for entry in runtime.audit.tail(50)
                    ]
                return [["status", "unknown"]]

            def switch_screen(self, name: str) -> None:
                rows = self._rows_for(name)
                title = {
                    "system": "System information",
                    "tools": "Tool registry",
                    "models": "Local models",
                    "memory": "Local memory",
                    "audit": "Audit log",
                }.get(name, name)
                if name == "audit":
                    screen = KeyValueScreen(title, ["Timestamp", "Event", "Details"], lambda rows=rows: rows)
                else:
                    screen = KeyValueScreen(title, ["Property", "Value"], lambda rows=rows: rows)
                self.push_screen(screen)

        return KaliMindApp(self.runtime)

    def run(self) -> None:
        app = self.build_app()
        app.run()


def run_tui(runtime: Any) -> None:
    KaliMindTUI(runtime).run()
