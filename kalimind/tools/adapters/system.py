"""Read-only system intelligence adapter.

The adapter executes a fixed helper script that imports KaliMind's system
modules and prints JSON. This keeps a single, auditable probe path instead of
shelling out to a chain of unrelated binaries.
"""

from __future__ import annotations

import sys
from collections.abc import Mapping
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase, write_script
from kalimind.tools.schemas import ActionSpec

SCRIPT_SOURCE = '''
import json
import sys

from kalimind.system import diagnostics, hardware, network, packages, services


def _default(value):
    if hasattr(value, "to_dict"):
        return value.to_dict()
    return str(value)


def main():
    action = sys.argv[1] if len(sys.argv) > 1 else "report"
    data = None
    if action == "report":
        data = hardware.collect().to_dict()
    elif action == "hardware":
        data = hardware.collect().to_dict()
    elif action == "network":
        data = network.NetworkInspector().inspect().to_dict()
    elif action == "packages":
        data = packages.PackageManager().summary()
    elif action == "services":
        data = services.ServiceController().list_services()
    elif action == "diagnostics":
        data = [check.to_dict() for check in diagnostics.run_diagnostics()]
    else:
        data = {"error": "unknown action"}
    print(json.dumps(data, default=_default, ensure_ascii=False))


if __name__ == "__main__":
    main()
'''


class SystemAdapter(AdapterBase):
    name = "system"
    category = "system"
    description = "Read-only system intelligence: OS, hardware, network, packages, services and diagnostics."
    documentation_source = "KaliMind system intelligence module (local implementation)."

    def __init__(self) -> None:
        super().__init__(sys.executable)

    def executable(self) -> str:
        return sys.executable

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "report": ActionSpec("report", "Collect a read-only snapshot of OS, CPU, memory, storage and GPU state."),
            "hardware": ActionSpec("hardware", "Collect hardware and GPU information."),
            "network": ActionSpec("network", "Collect interface, address and routing information."),
            "packages": ActionSpec("packages", "Summarise installed package counts."),
            "services": ActionSpec("services", "List systemd service states."),
            "diagnostics": ActionSpec("diagnostics", "Run local diagnostic checks."),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        script = write_script("system_probe", SCRIPT_SOURCE)
        return self._build(
            sys.executable,
            [script, action],
            risk=RiskLevel.LOW,
            purpose=f"System intelligence probe: {action}",
            action=action,
            metadata={"probe": True},
        )

    def documentation(self) -> str:
        return self.description + ". Actions: report, hardware, network, packages, services, diagnostics."
