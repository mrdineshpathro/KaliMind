"""Deterministic security policy engine.

The policy engine is the single source of truth for whether a command may run.
It deliberately has no dependency on the language model: AI-generated text can
never widen a permission, change a risk classification or disable a safeguard.
"""

from __future__ import annotations

import fnmatch
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from kalimind.utils.text import display_command


class RiskLevel(str, Enum):
    LOW = "LOW"
    MEDIUM = "MEDIUM"
    HIGH = "HIGH"
    BLOCKED = "BLOCKED"

    @property
    def rank(self) -> int:
        return {"LOW": 0, "MEDIUM": 1, "HIGH": 2, "BLOCKED": 3}[self.value]


class ExecutionMode(str, Enum):
    CHAT = "chat"
    SUGGEST = "suggest"
    PLAN = "plan"
    INTERACTIVE = "interactive"
    AUTO = "auto"
    OFFLINE = "offline"
    SAFE = "safe"
    DEBUG = "debug"

    @property
    def executes_commands(self) -> bool:
        return self in {
            ExecutionMode.INTERACTIVE,
            ExecutionMode.AUTO,
            ExecutionMode.OFFLINE,
            ExecutionMode.SAFE,
            ExecutionMode.DEBUG,
        }

    @property
    def allows_state_changes(self) -> bool:
        return self not in {ExecutionMode.CHAT, ExecutionMode.SUGGEST, ExecutionMode.PLAN}

    @property
    def allows_network(self) -> bool:
        return self not in {ExecutionMode.OFFLINE}


@dataclass
class CommandSpec:
    """A structured, non-shell command description."""

    executable: str
    arguments: tuple[str, ...] = ()
    working_directory: Optional[str] = None
    purpose: str = ""
    risk: RiskLevel = RiskLevel.LOW
    requires_sudo: bool = False
    timeout: Optional[float] = None
    action: str = ""
    tool: str = ""
    network: bool = False
    resource_limits: dict[str, Any] = field(default_factory=dict)
    allow_stdin: bool = False
    metadata: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if isinstance(self.arguments, list):
            self.arguments = tuple(str(argument) for argument in self.arguments)
        else:
            self.arguments = tuple(str(argument) for argument in self.arguments)
        if isinstance(self.risk, str):
            self.risk = RiskLevel(self.risk.upper())

    @property
    def command_line(self) -> str:
        return display_command(self)

    @property
    def elevated_command_line(self) -> str:
        if not self.requires_sudo:
            return self.command_line
        return "sudo " + self.command_line

    def to_dict(self) -> dict[str, Any]:
        return {
            "executable": self.executable,
            "arguments": list(self.arguments),
            "command_line": self.command_line,
            "working_directory": self.working_directory,
            "purpose": self.purpose,
            "risk": self.risk.value,
            "requires_sudo": self.requires_sudo,
            "timeout": self.timeout,
            "action": self.action,
            "tool": self.tool,
            "network": self.network,
        }


@dataclass
class ApprovalRequest:
    """Everything a human needs to decide about a proposed action."""

    title: str
    command: CommandSpec
    purpose: str
    expected_changes: str = ""
    risk: RiskLevel = RiskLevel.LOW
    requires_sudo: bool = False
    context: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "title": self.title,
            "command_line": self.command.command_line,
            "purpose": self.purpose,
            "expected_changes": self.expected_changes,
            "risk": self.risk.value,
            "requires_sudo": self.requires_sudo,
            "context": self.context,
        }


@dataclass
class PolicyDecision:
    allowed: bool
    risk: RiskLevel
    reason: str
    requires_approval: bool = False
    requires_sudo: bool = False
    mode: str = ""
    approved: bool = False
    network: bool = False

    def __bool__(self) -> bool:  # convenience for ``if decision:``
        return self.allowed


DEFAULT_BLOCKED_PATTERNS: tuple[str, ...] = (
    r"\bmkfs(\.[a-z0-9]+)?\b",
    r"\bdd\b[^\n]*\bof=/dev/(sd|nvme|hd|vd|xvd)",
    r"\b(shutdown|reboot|halt|poweroff|init\s+0|init\s+6)\b",
    r"\bpasswd\b[^\n]*\s(?:-d|--delete)\b",
    r":\(\)\s*\{[^}]*\}\s*;\s*:",  # fork bomb
    r"\bchmod\s+-R\s+0?777\s+/(\s|$)",
    r">>?\s*/etc/(passwd|shadow|sudoers)\b",
    r"\b(curl|wget)\b[^\n|]*\|\s*(?:ba|z|k|da)?sh\b",
    r"\brm\s+-[a-z]*r[a-z]*f?\s+(?:/|/\s|\*/\s|~/?(\s|$))",
    r"\b(wipefs|fdisk|parted|sgdisk)\b[^\n]*\b(?:-d|--delete|--zero)\b",
)

PROTECTED_PATHS: tuple[str, ...] = (
    "/",
    "/etc",
    "/usr",
    "/bin",
    "/sbin",
    "/lib",
    "/lib32",
    "/lib64",
    "/boot",
    "/dev",
    "/proc",
    "/sys",
    "/root",
    "/var/lib",
    "/var/cache",
)

WRITE_COMMANDS = frozenset(
    {
        "rm",
        "rmdir",
        "mv",
        "cp",
        "install",
        "chmod",
        "chown",
        "chgrp",
        "ln",
        "touch",
        "mkdir",
        "truncate",
        "shred",
        "tee",
        "sed",
        "tar",
        "unzip",
        "rsync",
        "apt",
        "apt-get",
        "dpkg",
        "systemctl",
        "ufw",
    }
)

_DANGEROUS_TARGETS = frozenset({"/", "/etc", "/usr", "/boot", "/var", "/lib", "/bin", "/sbin", "/dev", "/proc", "/sys", "/root"})


def _path_argument(argument: str) -> Optional[Path]:
    if not argument or argument.startswith("-"):
        return None
    if argument in {"-", "/dev/null"}:
        return None
    try:
        return Path(argument).expanduser()
    except (OSError, ValueError):
        return None


def _protected_target(arguments: Sequence[str]) -> Optional[str]:
    for argument in arguments:
        path = _path_argument(argument)
        if path is None:
            continue
        try:
            resolved = path.resolve()
        except OSError:
            continue
        text = str(resolved)
        for protected in _DANGEROUS_TARGETS:
            if text == protected or text.startswith(protected + "/"):
                if protected in {"/var", "/home"} and protected != "/var":
                    continue
                return text
    return None


class PolicyEngine:
    """Evaluate commands against the current execution mode and policy rules."""

    def __init__(
        self,
        mode: ExecutionMode | str = ExecutionMode.INTERACTIVE,
        config: Optional[Mapping[str, Any]] = None,
        approved_directories: Optional[Sequence[str]] = None,
        blocked_patterns: Optional[Sequence[str]] = None,
    ) -> None:
        self.mode = ExecutionMode(str(mode).lower()) if not isinstance(mode, ExecutionMode) else mode
        self.config = dict(config or {})
        self.approved_directories = [str(Path(item).expanduser().resolve()) for item in (approved_directories or [])]
        self.blocked_patterns = [re.compile(pattern, re.IGNORECASE) for pattern in (blocked_patterns or DEFAULT_BLOCKED_PATTERNS)]
        self.denied: list[dict[str, Any]] = []

    def blocked_pattern_match(self, spec: CommandSpec) -> Optional[str]:
        line = spec.command_line
        for pattern in self.blocked_patterns:
            match = pattern.search(line)
            if match:
                return match.group(0)
        return None

    def _protected_target(self, spec: CommandSpec) -> Optional[str]:
        if not spec.executable:
            return None
        executable = Path(spec.executable).name
        if executable not in WRITE_COMMANDS:
            return None
        return _protected_target(spec.arguments)

    def evaluate(
        self,
        spec: CommandSpec,
        *,
        approval_granted: bool = False,
        approval_denied: bool = False,
        working_directory: Optional[str] = None,
    ) -> PolicyDecision:
        risk = spec.risk
        mode = self.mode.value
        if risk == RiskLevel.BLOCKED:
            return self._deny(risk, "Command is classified as BLOCKED by the security policy", mode)

        pattern = self.blocked_pattern_match(spec)
        if pattern:
            return self._deny(risk, f"Command matches a blocked pattern: {pattern!r}", mode)

        protected = self._protected_target(spec)
        if protected:
            return self._deny(risk, f"Operation targets a protected system path: {protected}", mode)

        if not self.mode.executes_commands:
            return self._deny(risk, f"Mode '{self.mode.value}' does not execute commands", mode)

        if self.mode == ExecutionMode.SAFE and risk.rank >= RiskLevel.MEDIUM.rank:
            return self._deny(risk, "Safe Mode disables all state-changing operations", mode)

        if self.mode == ExecutionMode.OFFLINE and spec.network:
            return self._deny(risk, "Offline Mode blocks operations that use the network", mode)

        if working_directory and self.approved_directories:
            resolved = Path(working_directory).expanduser().resolve()
            if not any(resolved == Path(root) or resolved.is_relative_to(Path(root)) for root in self.approved_directories):
                return self._deny(risk, "Working directory is outside the approved directories", mode)

        requires_approval = self.requires_approval(risk)
        if approval_denied:
            return self._deny(risk, "The user denied this operation", mode, requires_approval=requires_approval)
        if requires_approval and not approval_granted:
            return PolicyDecision(
                allowed=False,
                risk=risk,
                reason=f"Operation requires explicit approval (risk {risk.value})",
                requires_approval=True,
                requires_sudo=spec.requires_sudo,
                mode=mode,
                network=spec.network,
            )
        return PolicyDecision(
            allowed=True,
            risk=risk,
            reason="Approved by deterministic policy",
            requires_approval=requires_approval,
            requires_sudo=spec.requires_sudo,
            mode=mode,
            approved=approval_granted,
            network=spec.network,
        )

    def requires_approval(self, risk: RiskLevel) -> bool:
        if risk == RiskLevel.LOW:
            return False
        if risk == RiskLevel.BLOCKED:
            return True
        if self.mode == ExecutionMode.SAFE:
            return True
        if risk == RiskLevel.MEDIUM:
            return bool(self.config.get("security", {}).get("require_approval_medium", True))
        return bool(self.config.get("security", {}).get("require_approval_high", True))

    def _deny(self, risk: RiskLevel, reason: str, mode: str, requires_approval: bool = False) -> PolicyDecision:
        self.denied.append({"reason": reason, "risk": risk.value, "mode": mode, "command": None})
        return PolicyDecision(
            allowed=False,
            risk=risk,
            reason=reason,
            requires_approval=requires_approval,
            requires_sudo=False,
            mode=mode,
        )


def is_network_command(executable: str) -> bool:
    return Path(executable).name in {
        "ping",
        "traceroute",
        "tracepath",
        "dig",
        "nslookup",
        "host",
        "curl",
        "wget",
        "nc",
        "ncat",
        "ssh",
        "scp",
        "sftp",
        "rsync",
        "git",
        "apt",
        "apt-get",
        "pip",
        "pip3",
    }


def risk_rank(risk: RiskLevel | str) -> int:
    level = RiskLevel(str(risk).upper())
    return level.rank


def wildcard_match(pattern: str, value: str) -> bool:
    return fnmatch.fnmatchcase(value, pattern)
