"""systemd and journal inspection adapters."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase
from kalimind.tools.registry import ToolArgumentError
from kalimind.tools.schemas import ActionSpec, int_arg, string_arg


class ServiceAdapter(AdapterBase):
    name = "services"
    category = "system_administration"
    description = "Inspect and manage systemd units through fixed, validated actions."
    documentation_source = "man systemctl, man journalctl"

    def __init__(self) -> None:
        super().__init__()

    def executable(self):
        return None

    def available(self) -> bool:
        from kalimind.tools.adapters.common import resolve_executable

        return resolve_executable("systemctl") is not None or resolve_executable("journalctl") is not None

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "is_active": ActionSpec("is_active", "Report whether a unit is active.", arguments={"unit": string_arg("unit", "Systemd unit name.", required=True)}),
            "status": ActionSpec("status", "Show unit status.", arguments={"unit": string_arg("unit", "Systemd unit name.", required=True)}),
            "list_units": ActionSpec("list_units", "List loaded service units."),
            "start": ActionSpec("start", "Start a unit.", arguments={"unit": string_arg("unit", "Systemd unit name.", required=True)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "stop": ActionSpec("stop", "Stop a unit.", arguments={"unit": string_arg("unit", "Systemd unit name.", required=True)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "restart": ActionSpec("restart", "Restart a unit.", arguments={"unit": string_arg("unit", "Systemd unit name.", required=True)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "reload": ActionSpec("reload", "Reload a unit's configuration.", arguments={"unit": string_arg("unit", "Systemd unit name.", required=True)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "enable": ActionSpec("enable", "Enable a unit.", arguments={"unit": string_arg("unit", "Systemd unit name.", required=True)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "disable": ActionSpec("disable", "Disable a unit.", arguments={"unit": string_arg("unit", "Systemd unit name.", required=True)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "recent": ActionSpec("recent", "Show recent journal entries.", arguments={"lines": int_arg("lines", "Number of entries.", default=200)}),
            "unit_logs": ActionSpec("unit_logs", "Show recent journal entries for a unit.", arguments={"unit": string_arg("unit", "Systemd unit name.", required=True), "lines": int_arg("lines", "Number of entries.", default=100)}),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        if action == "is_active":
            return self._build(self._resolve("systemctl"), ["is-active", str(arguments["unit"])], risk=RiskLevel.LOW, purpose="Check unit state", action=action)
        if action == "status":
            return self._build(self._resolve("systemctl"), ["status", str(arguments["unit"]), "--no-pager", "--full"], risk=RiskLevel.LOW, purpose="Show unit status", action=action)
        if action == "list_units":
            return self._build(self._resolve("systemctl"), ["list-units", "--type=service", "--no-pager"], risk=RiskLevel.LOW, purpose="List service units", action=action)
        if action in {"start", "stop", "restart", "reload", "enable", "disable"}:
            return self._build(self._resolve("systemctl"), [action, str(arguments["unit"])], risk=RiskLevel.HIGH, sudo=True, purpose=f"{action} unit", action=action)
        if action == "recent":
            lines = int(arguments.get("lines", 200) or 200)
            return self._build(self._resolve("journalctl"), ["-n", str(lines), "--no-pager"], risk=RiskLevel.LOW, purpose="Read recent journal", action=action)
        if action == "unit_logs":
            lines = int(arguments.get("lines", 100) or 100)
            return self._build(
                self._resolve("journalctl"),
                ["-u", str(arguments["unit"]), "-n", str(lines), "--no-pager"],
                risk=RiskLevel.LOW,
                purpose="Read unit logs",
                action=action,
            )
        raise ToolArgumentError(f"Unsupported services action: {action}")

    def documentation(self) -> str:
        return "systemctl is-active/status and journalctl are read-only; start/stop/restart/reload/enable/disable require approval and sudo."


class JournalAdapter(AdapterBase):
    name = "journalctl"
    category = "log_analysis"
    description = "Read journal entries, optionally filtered by unit."
    documentation_source = "man journalctl"

    def __init__(self) -> None:
        super().__init__()

    def executable(self):
        return None

    def available(self) -> bool:
        from kalimind.tools.adapters.common import resolve_executable

        return resolve_executable("journalctl") is not None

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "recent": ActionSpec("recent", "Show recent journal entries.", arguments={"lines": int_arg("lines", "Number of entries.", default=200)}),
            "unit": ActionSpec("unit", "Show entries for a unit.", arguments={"unit": string_arg("unit", "Systemd unit name.", required=True), "lines": int_arg("lines", "Number of entries.", default=100)}),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        if action == "recent":
            lines = int(arguments.get("lines", 200) or 200)
            return self._build(self._resolve("journalctl"), ["-n", str(lines), "--no-pager"], risk=RiskLevel.LOW, purpose="Read journal", action=action)
        if action == "unit":
            lines = int(arguments.get("lines", 100) or 100)
            return self._build(
                self._resolve("journalctl"),
                ["-u", str(arguments["unit"]), "-n", str(lines), "--no-pager"],
                risk=RiskLevel.LOW,
                purpose="Read unit journal",
                action=action,
            )
        raise ToolArgumentError(f"Unsupported journalctl action: {action}")

    def documentation(self) -> str:
        return "journalctl -n N --no-pager [-u UNIT]"
