"""Tool registry: adapter-backed execution plus documentation-only discovery."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.schemas import ActionSpec, ToolAdapter
from kalimind.utils.logging import get_logger

LOGGER = get_logger("tools")


class ToolRegistryError(RuntimeError):
    """Base error for registry operations."""


class ToolNotFoundError(ToolRegistryError):
    pass


class ActionNotFoundError(ToolRegistryError):
    pass


class ToolArgumentError(ToolRegistryError):
    pass


@dataclass
class Tool:
    name: str
    adapter: Optional[ToolAdapter]
    category: str = "system"
    description: str = ""
    executable: Optional[str] = None
    version: Optional[str] = None
    documentation_source: str = ""
    required_privileges: str = "user"
    risk: RiskLevel = RiskLevel.LOW
    execution_policies: list[str] = field(default_factory=list)
    discovered: bool = False

    def available(self) -> bool:
        if self.adapter is not None:
            return self.adapter.available()
        return bool(self.executable) and Path(str(self.executable)).exists()

    def actions(self) -> dict[str, ActionSpec]:
        if self.adapter is None:
            return {}
        return dict(self.adapter.actions())

    def get_action(self, action: str) -> Optional[ActionSpec]:
        return self.actions().get(action)


class ToolRegistry:
    """Central registry of executable adapters and discovered programs."""

    def __init__(self) -> None:
        self._tools: dict[str, Tool] = {}
        self._aliases: dict[str, str] = {}

    def register(self, adapter: ToolAdapter, *, version: Optional[str] = None, discovered: bool = False) -> Tool:
        executable = adapter.executable()
        tool = Tool(
            name=adapter.name,
            adapter=adapter,
            category=adapter.category,
            description=adapter.description or adapter.documentation(),
            executable=executable,
            version=version,
            documentation_source=adapter.documentation_source,
            required_privileges="root" if any(a.requires_sudo for a in adapter.actions().values()) else "user",
            risk=max((a.risk for a in adapter.actions().values()), key=lambda level: level.rank),
            execution_policies=sorted({a.name for a in adapter.actions().values()}),
            discovered=discovered,
        )
        self._tools[tool.name] = tool
        return tool

    def register_alias(self, alias: str, target: str) -> None:
        """Map an alternative executable name onto a canonical adapter."""

        if not alias or not target:
            return
        if target not in self._tools:
            raise ToolRegistryError(f"Alias target is not a registered tool: {target}")
        self._aliases[alias.lower()] = target

    def resolve_alias(self, name: str) -> str:
        return self._aliases.get(str(name).lower(), name)

    def register_discovered(
        self,
        name: str,
        executable: str,
        *,
        category: str = "unknown",
        description: str = "",
        version: Optional[str] = None,
    ) -> Tool:
        tool = Tool(
            name=name,
            adapter=None,
            category=category,
            description=description or f"Discovered executable: {executable}",
            executable=executable,
            version=version,
            documentation_source="local package metadata or manual page",
            required_privileges="unknown",
            risk=RiskLevel.BLOCKED,
            execution_policies=[],
            discovered=True,
        )
        self._tools[name] = tool
        return tool

    def get(self, name: str) -> Optional[Tool]:
        canonical = self._aliases.get(str(name).lower())
        if canonical is not None:
            return self._tools.get(canonical)
        return self._tools.get(name)

    def has(self, name: str) -> bool:
        return self.get(name) is not None

    def __contains__(self, name: str) -> bool:
        return self.has(name)

    def __len__(self) -> int:
        return len(self._tools)

    def tool_names(self) -> list[str]:
        return sorted(self._tools)

    def available(self, name: str) -> bool:
        tool = self.get(name)
        try:
            return bool(tool and tool.available())
        except Exception:
            return False

    def list_tools(self, *, category: Optional[str] = None, installed_only: bool = False) -> list[Tool]:
        tools = list(self._tools.values())
        if category:
            tools = [tool for tool in tools if tool.category == category]
        if installed_only:
            tools = [tool for tool in tools if tool.available()]
        return sorted(tools, key=lambda tool: tool.name)

    def categories(self) -> list[str]:
        return sorted({tool.category for tool in self._tools.values()})

    def search(self, query: str) -> list[Tool]:
        needle = (query or "").lower()
        if not needle:
            return self.list_tools()
        matches = []
        for tool in self._tools.values():
            haystack = " ".join(
                [tool.name, tool.description, tool.category, " ".join(tool.actions()), tool.name]
            ).lower()
            aliases = [alias for alias, target in self._aliases.items() if target == tool.name]
            if needle in haystack or tool.name.lower().startswith(needle) or any(needle in alias for alias in aliases):
                matches.append(tool)
        return sorted(matches, key=lambda tool: tool.name)

    def build_command(self, tool_name: str, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        tool = self.get(tool_name)
        if tool is None:
            raise ToolNotFoundError(f"Unknown tool: {tool_name}")
        if tool.adapter is None:
            raise ToolArgumentError(
                f"Tool '{tool_name}' is documentation-only; no execution adapter is registered"
            )
        action_spec = tool.get_action(action)
        if action_spec is None:
            raise ActionNotFoundError(
                f"Tool '{tool_name}' does not support action '{action}'. "
                f"Supported: {', '.join(tool.actions()) or 'none'}"
            )
        problems = action_spec.validate_arguments(arguments)
        if problems:
            raise ToolArgumentError("; ".join(problems))
        command = tool.adapter.build_command(action, dict(arguments))
        if command.tool == "":
            command.tool = tool.name
        if command.action == "":
            command.action = action
        if command.risk == RiskLevel.LOW and action_spec.risk != RiskLevel.LOW:
            command.risk = action_spec.risk
        if action_spec.requires_sudo:
            command.requires_sudo = True
        if action_spec.network:
            command.network = True
        if command.timeout is None:
            command.timeout = action_spec.timeout
        return command

    def documentation(self, tool_name: str) -> str:
        tool = self.get(tool_name)
        if tool is None:
            return ""
        if tool.adapter is not None:
            return tool.adapter.documentation()
        return tool.description
