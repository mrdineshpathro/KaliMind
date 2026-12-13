"""Console formatting helpers with graceful plain-text fallback."""

from __future__ import annotations

import os
from collections.abc import Iterable, Sequence
from typing import Any, Optional

from kalimind.security.policy import ApprovalRequest, RiskLevel
from kalimind.ui.themes import ANSI, Theme, supports_color


class Console:
    """Small formatting facade used by the CLI, dashboard and prompts."""

    def __init__(self, theme: Optional[Theme] = None, color_mode: str = "auto") -> None:
        self.theme = theme or Theme("kali-dark")
        self.color = supports_color(color_mode)
        self._rich_console = None
        self._rich_table = None
        if self.color:
            try:
                from rich.console import Console as RichConsole

                self._rich_console = RichConsole()
            except Exception:  # pragma: no cover - rich is optional
                self._rich_console = None

    # ------------------------------------------------------------------
    # Styling
    # ------------------------------------------------------------------

    def style(self, text: str, role: str = "highlight", *, bold: bool = False) -> str:
        if not self.color or not text:
            return text
        name = self.theme.color(role)
        return f"{ANSI.get(name, '')}{text}{ANSI['reset']}"

    def success(self, text: str) -> str:
        return self.style(text, "success")

    def warning(self, text: str) -> str:
        return self.style(text, "warning")

    def error(self, text: str) -> str:
        return self.style(text, "error")

    def info(self, text: str) -> str:
        return self.style(text, "info")

    def muted(self, text: str) -> str:
        return self.style(text, "muted")

    def accent(self, text: str) -> str:
        return self.style(text, "accent")

    def primary(self, text: str) -> str:
        return self.style(text, "primary")

    def bold(self, text: str) -> str:
        if not self.color:
            return text
        return f"{ANSI['bold']}{text}{ANSI['reset']}"

    # ------------------------------------------------------------------
    # Output primitives
    # ------------------------------------------------------------------

    def line(self, text: str = "", *, role: Optional[str] = None) -> None:
        if role:
            text = self.style(text, role)
        print(text, flush=True)

    def blank(self, count: int = 1) -> None:
        for _ in range(count):
            print(flush=True)

    def rule(self, title: str = "") -> None:
        width = max(40, min(self._terminal_width(), 100))
        if title:
            label = f" {title} "
            left = max(0, (width - len(label) - 1) // 2)
            right = max(0, width - left - len(label) - 1)
            print(self.accent("-" * left + label + "-" * right))
        else:
            print(self.accent("-" * width))

    def _terminal_width(self) -> int:
        try:
            return os.get_terminal_size().columns
        except OSError:
            return 80

    def status_line(self, status: str, message: str) -> None:
        role = {
            "ok": "success",
            "success": "success",
            "warn": "warning",
            "warning": "warning",
            "error": "error",
            "fail": "error",
            "info": "info",
        }.get(status.lower(), "info")
        print(f"{self.style(status.upper(), role):<10} {message}")

    def table(
        self,
        headers: Sequence[str],
        rows: Iterable[Sequence[Any]],
        *,
        title: Optional[str] = None,
        max_width: Optional[int] = None,
    ) -> None:
        materialized = [list(row) for row in rows]
        if title:
            print(self.bold(title))
        if self._rich_console is not None:
            try:
                from rich.table import Table

                table = Table(show_header=True, header_style=self.theme.primary)
                for header in headers:
                    table.add_column(str(header))
                for row in materialized:
                    table.add_row(*[str(cell) for cell in row])
                self._rich_console.print(table)
                return
            except Exception:  # pragma: no cover - fallback path
                pass
        widths = [len(str(header)) for header in headers]
        for row in materialized:
            for index, cell in enumerate(row):
                if index < len(widths):
                    widths[index] = max(widths[index], len(str(cell)))
        if max_width:
            total = sum(widths) + max(0, len(widths) - 1) * 2
            if total > max_width:
                scale = max_width / total
                widths = [max(8, int(width * scale)) for width in widths]
        header_line = "  ".join(str(header).ljust(widths[i]) for i, header in enumerate(headers))
        print(self.bold(header_line))
        print("  ".join("-" * width for width in widths))
        for row in materialized:
            cells = []
            for index, cell in enumerate(row):
                text = str(cell)
                if index < len(widths):
                    cells.append(text.ljust(widths[index]))
                else:
                    cells.append(text)
            print("  ".join(cells))

    def progress_bar(self, fraction: float, *, width: int = 30, label: str = "") -> str:
        clamped = max(0.0, min(1.0, float(fraction)))
        filled = round(clamped * width)
        bar = "=" * filled + "-" * (width - filled)
        return f"{label} [{self.style(bar, 'success')}] {clamped * 100:.0f}%"

    def command_preview(self, command_line: str, risk: RiskLevel | str = RiskLevel.LOW, *, elevated: bool = False) -> str:
        level = RiskLevel(str(risk).upper()) if not isinstance(risk, RiskLevel) else risk
        role = {
            RiskLevel.LOW: "success",
            RiskLevel.MEDIUM: "warning",
            RiskLevel.HIGH: "error",
            RiskLevel.BLOCKED: "error",
        }[level]
        prefix = "sudo " if elevated else ""
        return f"{self.style('$', 'muted')} {prefix}{command_line}  {self.style(f'[{level.value}]', role)}"

    def diff(self, diff_text: str) -> None:
        if not diff_text:
            return
        for line in diff_text.splitlines():
            if line.startswith("+") and not line.startswith("+++"):
                print(self.style(line, "success"))
            elif line.startswith("-") and not line.startswith("---"):
                print(self.style(line, "error"))
            elif line.startswith("@@"):
                print(self.style(line, "info"))
            else:
                print(line)

    def panel(self, title: str, body: Iterable[str]) -> None:
        lines = list(body)
        width = max(30, min(self._terminal_width(), 96))
        print(self.bold(self.style(f"+{title}".ljust(width - 1) + "+")))
        for line in lines:
            print(self.style("|", "accent") + " " + str(line).ljust(width - 3) + self.style("|", "accent"))
        print(self.style("+" + "-" * (width - 2) + "+", "accent"))

    # ------------------------------------------------------------------
    # Interactive prompts
    # ------------------------------------------------------------------

    def ask_yes_no(self, question: str, *, default: bool = False) -> bool:
        suffix = "[Y/n]" if default else "[y/N]"
        try:
            answer = input(f"{question} {suffix} ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            return False
        if not answer:
            return default
        return answer in {"y", "yes", "yeah", "ok", "sure"}

    def ask_text(self, question: str, *, default: str = "") -> str:
        try:
            answer = input(f"{question}" + (f" [{default}]" if default else "") + ": ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return default
        return answer or default

    def ask_choice(
        self,
        question: str,
        choices: Sequence[str],
        *,
        default: int = 0,
        required: bool = False,
    ) -> Optional[int]:
        """Prompt for a numbered choice.

        ``required`` makes the prompt fail closed: when input is unavailable
        (closed stdin or an interrupted prompt) it returns ``None`` instead of
        silently selecting the default option.
        """
        if not choices:
            return None
        for index, choice in enumerate(choices, start=1):
            print(f"  {index}. {choice}")
        while True:
            try:
                answer = input(f"{question} [1-{len(choices)}] (default {default + 1}): ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return None if required else default
            if not answer:
                return default
            try:
                index = int(answer) - 1
            except ValueError:
                if required:
                    print("Please enter a number from the list.")
                    continue
                return default
            if 0 <= index < len(choices):
                return index
            if required:
                print(f"Please enter a number between 1 and {len(choices)}.")
                continue
            return default

    def approval_screen(self, request: ApprovalRequest) -> bool:
        self.blank()
        self.rule("APPROVAL REQUIRED")
        self.status_line("risk", f"{request.risk.value} - {request.title}")
        print(self.muted(request.purpose))
        if request.expected_changes:
            print(self.bold("Expected changes:"))
            for line in str(request.expected_changes).splitlines()[:20]:
                print("  " + line)
        print(self.bold("Command:"))
        print(self.command_preview(request.command.command_line, request.risk, elevated=request.requires_sudo))
        if request.requires_sudo:
            print(self.warning("This command requests administrative privileges through sudo."))
        print(self.muted("Nothing has been executed yet."))
        return self.ask_yes_no("Proceed with this operation?")


class ApprovalConsole:
    """Callable approval callback used by the interactive CLI."""

    def __init__(self, console: Console, *, assume_yes: bool = False, allow_high: bool = False) -> None:
        self.console = console
        self.assume_yes = assume_yes
        self.allow_high = allow_high

    def __call__(self, request: ApprovalRequest) -> bool:
        if self.assume_yes and request.risk.value in {"LOW", "MEDIUM"}:
            return True
        if self.assume_yes and request.risk.value == "HIGH" and self.allow_high:
            return True
        return self.console.approval_screen(request)


def render_risk_badge(risk: RiskLevel | str) -> str:
    level = RiskLevel(str(risk).upper()) if not isinstance(risk, RiskLevel) else risk
    return level.value
