"""Process inspection adapters."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase, resolve_executable
from kalimind.tools.schemas import ActionSpec, enum_arg, string_arg


class ProcessAdapter(AdapterBase):
    name = "processes"
    category = "monitoring"
    description = "Read-only process inspection (ps, pgrep)."
    documentation_source = "man ps, man pgrep"

    def __init__(self) -> None:
        super().__init__()

    def executable(self):
        return None

    def available(self) -> bool:
        return resolve_executable("ps") is not None or resolve_executable("pgrep") is not None

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "list": ActionSpec(
                "list",
                "List processes with CPU and memory usage.",
                arguments={
                    "sort": enum_arg("sort", "Sort order.", default="cpu", allowed_values=["cpu", "memory"]),
                    "limit": enum_arg("limit", "Number of rows.", default="15"),
                },
            ),
            "find": ActionSpec("find", "Find processes matching a name pattern.", arguments={"pattern": string_arg("pattern", "Process name or command pattern.", required=True)}),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        if action == "find":
            pattern = str(arguments.get("pattern", ""))
            executable = self._resolve("pgrep")
            return self._build(executable, ["-a", pattern], risk=RiskLevel.LOW, purpose="Find processes", action=action)
        executable = self._resolve("ps")
        sort = arguments.get("sort", "cpu")
        if sort == "memory":
            return self._build(executable, ["aux", "--sort=-%mem"], risk=RiskLevel.LOW, purpose="List processes sorted by memory", action=action)
        return self._build(executable, ["aux", "--sort=-%cpu"], risk=RiskLevel.LOW, purpose="List processes sorted by CPU", action=action)

    def documentation(self) -> str:
        return "ps aux --sort=-%cpu; pgrep -a <pattern>"
