"""Session-scoped permission management and approval bookkeeping."""

from __future__ import annotations

import os
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Dict

from kalimind.security.policy import CommandSpec, ExecutionMode, RiskLevel
from kalimind.utils.text import display_command


@dataclass
class ApprovalGrant:
    key: str
    granted_at: float
    expires_at: float
    risk: str
    command_line: str

    def expired(self) -> bool:
        return time.time() >= self.expires_at


class PermissionManager:
    """Tracks approvals granted during an interactive session.

    Approvals are deliberately not persisted to disk and never survive a
    process restart. A remembered approval applies only to the exact command
    specification that was approved.
    """

    def __init__(self, mode: ExecutionMode | str = ExecutionMode.INTERACTIVE, ttl_seconds: int = 300):
        self.mode = ExecutionMode(str(mode).lower()) if not isinstance(mode, ExecutionMode) else mode
        self.ttl_seconds = max(1, int(ttl_seconds))
        self._grants: Dict[str, ApprovalGrant] = {}
        self._lock = threading.Lock()
        self._denied: list[str] = []

    def set_mode(self, mode: ExecutionMode | str) -> ExecutionMode:
        self.mode = ExecutionMode(str(mode).lower()) if not isinstance(mode, ExecutionMode) else mode
        return self.mode

    def approve(self, spec: CommandSpec, *, remember: bool = False) -> None:
        key = spec_key(spec)
        with self._lock:
            self._grants[key] = ApprovalGrant(
                key=key,
                granted_at=time.time(),
                expires_at=time.time() + self.ttl_seconds,
                risk=spec.risk.value,
                command_line=display_command(spec),
            )

    def is_approved(self, spec: CommandSpec) -> bool:
        key = spec_key(spec)
        with self._lock:
            grant = self._grants.get(key)
            if grant is None:
                return False
            if grant.expired():
                self._grants.pop(key, None)
                return False
            return True

    def deny(self, spec: CommandSpec) -> None:
        self._denied.append(display_command(spec))

    def denied_commands(self) -> list[str]:
        return list(self._denied)

    def clear(self) -> None:
        with self._lock:
            self._grants.clear()
            self._denied.clear()

    def revoke(self, spec: CommandSpec) -> bool:
        return self._grants.pop(spec_key(spec), None) is not None

    def grants(self) -> list[ApprovalGrant]:
        with self._lock:
            live = [grant for grant in self._grants.values() if not grant.expired()]
            return live

    def can_execute(self, spec: CommandSpec) -> bool:
        return self.mode.executes_commands and spec.risk != RiskLevel.BLOCKED


def spec_key(spec: CommandSpec) -> str:
    """Stable key identifying one exact command specification."""

    import hashlib

    payload = "|".join(
        [
            str(Path(spec.executable).name),
            "\x1f".join(spec.arguments),
            spec.working_directory or "",
            spec.requires_sudo.__str__(),
        ]
    )
    return hashlib.sha256(payload.encode("utf-8", errors="replace")).hexdigest()[:24]


def require_non_root() -> None:
    """Refuse to run the application as root.

    The agent, model backends and SQLite database are user-owned services. A
    root process would silently defeat the privilege boundary enforced by the
    policy engine and the sudo broker.
    """

    if hasattr(os, "geteuid") and os.geteuid() == 0:
        raise RuntimeError("KaliMind AI must not run as root; run it as a normal user")


def approved_directories_for(spec: CommandSpec) -> list[Path]:
    if spec.working_directory:
        return [Path(spec.working_directory)]
    return [Path.cwd()]
