"""Shared helpers for system probes."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Optional

from kalimind.core.executor import CommandExecutor


def probe_config() -> dict[str, Any]:
    config = {
        "execution": {
            "mode": "interactive",
            "command_timeout": 15,
            "output_limit": 65536,
            "approved_directories": [],
        },
        "security": {"require_approval_medium": True, "require_approval_high": True},
    }
    return config


class Probe:
    """Runs read-only probes through the shared executor."""

    def __init__(self, config: Optional[Mapping[str, Any]] = None) -> None:
        self.executor = CommandExecutor(config=dict(config or probe_config()))

    def run(self, spec, timeout: float = 15.0):
        if spec.timeout is None:
            spec.timeout = timeout
        return self.executor.execute(spec, approval_granted=True)

    def output(self, spec) -> str:
        result = self.run(spec)
        return result.combined_output()

    def json(self, spec) -> Any:
        result = self.run(spec)
        if not result.stdout.strip():
            return None
        import json

        try:
            return json.loads(result.stdout)
        except ValueError:
            return None
