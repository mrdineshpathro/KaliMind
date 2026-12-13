"""Plugin interfaces and manifest types."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Dict, List

SUPPORTED_PERMISSIONS = (
    "tools:read",
    "tools:execute",
    "memory:read",
    "memory:write",
    "network:local",
    "inference:register",
    "ui:panel",
    "config:read",
)

SUPPORTED_RISK_LEVELS = ("low", "medium", "high")


@dataclass
class PluginManifest:
    name: str
    version: str
    author: str = ""
    description: str = ""
    permissions: List[str] = field(default_factory=list)
    operations: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)
    risk: str = "low"
    entry_point: str = ""
    enabled: bool = False
    source: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "author": self.author,
            "description": self.description,
            "permissions": list(self.permissions),
            "operations": list(self.operations),
            "dependencies": list(self.dependencies),
            "risk": self.risk,
            "entry_point": self.entry_point,
            "enabled": self.enabled,
            "source": self.source,
        }


def validate_manifest(raw: Mapping[str, Any], source: str = "") -> PluginManifest:
    """Validate untrusted manifest data; raise ValueError on unsafe content."""

    if not isinstance(raw, Mapping):
        raise ValueError("plugin manifest must be a mapping")
    name = str(raw.get("name", "")).strip()
    version = str(raw.get("version", "")).strip()
    if not name or not version:
        raise ValueError("plugin manifest requires name and version")
    import re

    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.\-]{1,63}", name):
        raise ValueError("invalid plugin name")
    if not re.fullmatch(r"\d+(?:\.\d+){0,2}(?:[-+][A-Za-z0-9.\-]+)?", version):
        raise ValueError("invalid plugin version")
    permissions = [str(item) for item in raw.get("permissions") or []]
    unknown = [item for item in permissions if item not in SUPPORTED_PERMISSIONS]
    if unknown:
        raise ValueError(f"unsupported plugin permissions: {', '.join(unknown)}")
    risk = str(raw.get("risk", "low")).lower()
    if risk not in SUPPORTED_RISK_LEVELS:
        raise ValueError("invalid plugin risk classification")
    return PluginManifest(
        name=name,
        version=version,
        author=str(raw.get("author", "")),
        description=str(raw.get("description", "")),
        permissions=permissions,
        operations=[str(item) for item in raw.get("operations") or []],
        dependencies=[str(item) for item in raw.get("dependencies") or []],
        risk=risk,
        entry_point=str(raw.get("entry_point", "")),
        enabled=bool(raw.get("enabled", False)),
        source=source,
    )


class Plugin:
    """Optional base class for plugin modules.

    Plugins may register adapters, diagnostic routines or UI panels. They never
    receive privileged execution capabilities beyond the central policy engine.
    """

    def __init__(self, manifest: PluginManifest) -> None:
        self.manifest = manifest

    def on_load(self) -> None:
        """Called after the module is imported and the plugin is enabled."""

    def on_unload(self) -> None:
        """Called before the plugin is disabled or unloaded."""

    def register_adapters(self, registry: Any) -> None:
        """Register zero or more ToolAdapter instances with a registry."""

    def register_panels(self, app: Any) -> None:
        """Optionally register TUI panels."""
