"""Defensive security inspection adapters.

Only local, read-only inspection and explicitly approved firewall changes are
supported. Offensive operations are deliberately out of scope.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase
from kalimind.tools.registry import ToolArgumentError
from kalimind.tools.schemas import ActionSpec, int_arg


class SecurityAdapter(AdapterBase):
    name = "security"
    category = "defensive_security"
    description = "Read-only identity, firewall and kernel-hardening inspection."
    documentation_source = "man ufw, man nft, man aa-status"

    def __init__(self) -> None:
        super().__init__()

    def executable(self):
        return None

    def available(self) -> bool:
        from kalimind.tools.adapters.common import resolve_executable

        return resolve_executable("ufw") is not None or resolve_executable("nft") is not None or resolve_executable("id") is not None

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "identity": ActionSpec("identity", "Show the current user and group context."),
            "ufw_status": ActionSpec("ufw_status", "Show UFW firewall status."),
            "nft_list": ActionSpec("nft_list", "List the active nftables ruleset."),
            "aa_status": ActionSpec("aa_status", "Show AppArmor profile enforcement status."),
            "last": ActionSpec("last", "Show recent login records.", arguments={"lines": int_arg("lines", "Number of records.", default=20)}),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        if action == "identity":
            return self._build(self._resolve("id"), [], risk=RiskLevel.LOW, purpose="Show identity", action=action)
        if action == "ufw_status":
            return self._build(self._resolve("ufw"), ["status", "verbose"], risk=RiskLevel.LOW, purpose="Show UFW status", action=action)
        if action == "nft_list":
            return self._build(self._resolve("nft"), ["list", "ruleset"], risk=RiskLevel.LOW, purpose="List nftables rules", action=action)
        if action == "aa_status":
            return self._build(self._resolve("aa-status"), [], risk=RiskLevel.LOW, purpose="Show AppArmor status", action=action)
        if action == "last":
            lines = int(arguments.get("lines", 20) or 20)
            return self._build(self._resolve("last"), ["-n", str(lines)], risk=RiskLevel.LOW, purpose="Show recent logins", action=action)
        raise ToolArgumentError(f"Unsupported security action: {action}")

    def documentation(self) -> str:
        return "Read-only identity, firewall and AppArmor inspection. No exploitation or credential attacks are supported."

