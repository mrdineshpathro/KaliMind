"""APT package management adapters."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase
from kalimind.tools.registry import ToolArgumentError
from kalimind.tools.schemas import ActionSpec, string_arg

PACKAGE_PATTERN = r"^[a-z0-9][a-z0-9+.\-]*$"


class PackagesAdapter(AdapterBase):
    name = "packages"
    category = "package_management"
    description = "Structured APT operations: search, inspect, simulate and approved changes."
    documentation_source = "man apt-get, man apt-cache, man dpkg"

    def __init__(self) -> None:
        super().__init__()

    def executable(self):
        return None

    def available(self) -> bool:
        from kalimind.tools.adapters.common import resolve_executable

        return resolve_executable("apt-get") is not None or resolve_executable("apt-cache") is not None

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "search": ActionSpec("search", "Search the package index.", arguments={"query": string_arg("query", "Search terms.", required=True)}),
            "policy": ActionSpec("policy", "Show the candidate version and repository for a package.", arguments={"package": string_arg("package", "Package name.", required=True, pattern=PACKAGE_PATTERN)}),
            "installed": ActionSpec("installed", "Check whether a package is installed.", arguments={"package": string_arg("package", "Package name.", required=True, pattern=PACKAGE_PATTERN)}),
            "simulate_install": ActionSpec("simulate_install", "Simulate an installation without changing the system.", arguments={"package": string_arg("package", "Package name.", required=True, pattern=PACKAGE_PATTERN)}),
            "simulate_remove": ActionSpec("simulate_remove", "Simulate a removal without changing the system.", arguments={"package": string_arg("package", "Package name.", required=True, pattern=PACKAGE_PATTERN)}),
            "simulate_upgrade": ActionSpec("simulate_upgrade", "Simulate upgrading all installed packages."),
            "update_index": ActionSpec("update_index", "Refresh APT package metadata.", risk=RiskLevel.HIGH, requires_sudo=True),
            "install": ActionSpec("install", "Install a package.", arguments={"package": string_arg("package", "Package name.", required=True, pattern=PACKAGE_PATTERN)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "upgrade": ActionSpec("upgrade", "Upgrade installed packages.", arguments={"package": string_arg("package", "Optional package to upgrade first.", default=None, pattern=PACKAGE_PATTERN)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "remove": ActionSpec("remove", "Remove a package.", arguments={"package": string_arg("package", "Package name.", required=True, pattern=PACKAGE_PATTERN)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "purge": ActionSpec("purge", "Remove a package and its configuration files.", arguments={"package": string_arg("package", "Package name.", required=True, pattern=PACKAGE_PATTERN)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "check": ActionSpec("check", "Check the package database for consistency."),
            "clean": ActionSpec("clean", "Remove cached package archives.", risk=RiskLevel.MEDIUM),
            "autoremove": ActionSpec("autoremove", "Remove automatically installed packages that are no longer needed.", risk=RiskLevel.HIGH, requires_sudo=True),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        if action == "search":
            executable = self._resolve("apt-cache")
            return self._build(executable, ["search", str(arguments["query"])], risk=RiskLevel.LOW, purpose="Search packages", action=action)
        if action == "policy":
            executable = self._resolve("apt-cache")
            return self._build(executable, ["policy", str(arguments["package"])], risk=RiskLevel.LOW, purpose="Inspect package candidate", action=action)
        if action == "installed":
            executable = self._resolve("dpkg")
            return self._build(executable, ["-s", str(arguments["package"])], risk=RiskLevel.LOW, purpose="Check installed package", action=action)
        if action == "simulate_install":
            executable = self._resolve("apt-get")
            return self._build(executable, ["-s", "install", str(arguments["package"])], risk=RiskLevel.LOW, purpose="Simulate installation", action=action)
        if action == "simulate_remove":
            executable = self._resolve("apt-get")
            return self._build(executable, ["-s", "remove", str(arguments["package"])], risk=RiskLevel.LOW, purpose="Simulate removal", action=action)
        if action == "simulate_upgrade":
            executable = self._resolve("apt-get")
            return self._build(executable, ["-s", "upgrade"], risk=RiskLevel.LOW, purpose="Simulate upgrade", action=action)
        if action == "update_index":
            executable = self._resolve("apt-get")
            return self._build(executable, ["update"], risk=RiskLevel.HIGH, sudo=True, purpose="Refresh package index", action=action)
        if action == "install":
            executable = self._resolve("apt-get")
            return self._build(
                executable,
                ["install", "-y", str(arguments["package"])],
                risk=RiskLevel.HIGH,
                sudo=True,
                purpose=f"Install {arguments['package']}",
                action=action,
            )
        if action == "upgrade":
            executable = self._resolve("apt-get")
            command = ["upgrade", "-y"]
            package = arguments.get("package")
            if package:
                command.append(str(package))
            return self._build(executable, command, risk=RiskLevel.HIGH, sudo=True, purpose="Upgrade packages", action=action)
        if action == "remove":
            executable = self._resolve("apt-get")
            return self._build(executable, ["remove", "-y", str(arguments["package"])], risk=RiskLevel.HIGH, sudo=True, purpose="Remove package", action=action)
        if action == "purge":
            executable = self._resolve("apt-get")
            return self._build(executable, ["purge", "-y", str(arguments["package"])], risk=RiskLevel.HIGH, sudo=True, purpose="Purge package", action=action)
        if action == "check":
            executable = self._resolve("apt-get")
            return self._build(executable, ["check"], risk=RiskLevel.LOW, purpose="Check package database", action=action)
        if action == "clean":
            executable = self._resolve("apt-get")
            return self._build(executable, ["clean"], risk=RiskLevel.MEDIUM, sudo=False, purpose="Clean package cache", action=action)
        if action == "autoremove":
            executable = self._resolve("apt-get")
            return self._build(executable, ["autoremove", "-y"], risk=RiskLevel.HIGH, sudo=True, purpose="Remove unused dependencies", action=action)
        raise ToolArgumentError(f"Unsupported packages action: {action}")

    def documentation(self) -> str:
        return (
            "apt-cache search/policy and dpkg -s are read-only. apt-get update/install/upgrade/remove/purge/autoremove "
            "are privileged, high-risk actions requiring explicit approval."
        )


def _validate_package_name(value: str) -> bool:
    import re

    return bool(re.fullmatch(PACKAGE_PATTERN, value))
