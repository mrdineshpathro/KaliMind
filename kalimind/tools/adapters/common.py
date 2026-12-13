"""Shared helpers for tool adapters."""

from __future__ import annotations

import hashlib
import os
import shutil
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any, Optional

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.registry import ToolArgumentError
from kalimind.tools.schemas import ToolAdapter
from kalimind.utils.fs import atomic_write_text
from kalimind.utils.paths import cache_dir


def resolve_executable(*names: str) -> Optional[str]:
    """Resolve an executable by PATH first, then common system directories."""

    for name in names:
        if not name:
            continue
        found = shutil.which(name)
        if found:
            return found
        for directory in ("/usr/sbin", "/sbin", "/usr/bin", "/bin", "/usr/local/sbin", "/usr/local/bin"):
            candidate = Path(directory) / name
            try:
                if candidate.is_file() and os.access(str(candidate), os.X_OK):
                    return str(candidate)
            except OSError:
                continue
    return None


def write_script(name: str, source: str) -> Path:
    """Write (or reuse) a fixed helper script inside the cache directory."""

    digest = hashlib.sha256(source.encode("utf-8")).hexdigest()[:16]
    directory = cache_dir() / "scripts"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{name}-{digest}.py"
    if not path.exists():
        atomic_write_text(path, source)
        try:
            os.chmod(path, 0o644)
        except OSError:
            pass
    return path


class AdapterBase(ToolAdapter):
    """Convenience base class implementing argument validation and spec creation."""

    def _validate(self, action: str, arguments: Mapping[str, Any]) -> None:
        action_spec = self.actions().get(action)
        if action_spec is None:
            raise ToolArgumentError(f"Unsupported action '{action}' for tool '{self.name}'")
        problems = action_spec.validate_arguments(arguments)
        if problems:
            raise ToolArgumentError("; ".join(problems))

    def _build(
        self,
        executable: str,
        arguments: Sequence[Any],
        *,
        risk: RiskLevel,
        sudo: bool = False,
        network: bool = False,
        timeout: Optional[float] = None,
        purpose: str = "",
        action: str = "",
        allow_stdin: bool = False,
        metadata: Optional[dict[str, Any]] = None,
    ) -> CommandSpec:
        return CommandSpec(
            executable=executable,
            arguments=tuple(str(argument) for argument in arguments),
            purpose=purpose,
            risk=risk,
            requires_sudo=sudo,
            timeout=timeout,
            action=action,
            tool=self.name,
            network=network,
            allow_stdin=allow_stdin,
            metadata=dict(metadata or {}),
        )

    def _resolve(self, *names: str) -> str:
        path = resolve_executable(*names)
        if path is None:
            raise ToolArgumentError(f"Required executable not found: {', '.join(names)}")
        return path


