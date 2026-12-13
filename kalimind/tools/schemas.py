"""Structured tool/action/argument schemas used by adapters and the registry."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from kalimind.security.policy import CommandSpec, RiskLevel


@dataclass
class ArgumentSpec:
    name: str
    type: str = "string"
    required: bool = False
    default: Any = None
    description: str = ""
    allowed_values: Sequence[str] = ()
    pattern: Optional[str] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None

    def validate(self, value: Any) -> list[str]:
        problems: list[str] = []
        if value is None:
            if self.required:
                return [f"missing required argument '{self.name}'"]
            return []
        if self.type == "bool" and not isinstance(value, bool):
            problems.append(f"argument '{self.name}' must be a boolean")
        elif self.type == "int" and (not isinstance(value, int) or isinstance(value, bool)):
            problems.append(f"argument '{self.name}' must be an integer")
        elif self.type == "float" and (not isinstance(value, (int, float)) or isinstance(value, bool)):
            problems.append(f"argument '{self.name}' must be numeric")
        elif self.type in {"string", "path"} and not isinstance(value, str):
            problems.append(f"argument '{self.name}' must be a string")
        elif self.type == "list" and not isinstance(value, (list, tuple)):
            problems.append(f"argument '{self.name}' must be a list")
        if self.allowed_values and value not in self.allowed_values:
            problems.append(
                f"argument '{self.name}' must be one of: {', '.join(str(item) for item in self.allowed_values)}"
            )
        if self.pattern and isinstance(value, str):
            import re

            if not re.fullmatch(self.pattern, value):
                problems.append(f"argument '{self.name}' does not match the required pattern")
        if self.min_value is not None and isinstance(value, (int, float)) and value < self.min_value:
            problems.append(f"argument '{self.name}' must be >= {self.min_value}")
        if self.max_value is not None and isinstance(value, (int, float)) and value > self.max_value:
            problems.append(f"argument '{self.name}' must be <= {self.max_value}")
        return problems


@dataclass
class ActionSpec:
    name: str
    description: str
    arguments: dict[str, ArgumentSpec] = field(default_factory=dict)
    risk: RiskLevel = RiskLevel.LOW
    requires_sudo: bool = False
    network: bool = False
    timeout: Optional[float] = None
    examples: Sequence[Sequence[str]] = ()
    output_hint: str = ""

    def validate_arguments(self, arguments: Mapping[str, Any]) -> list[str]:
        unknown = [key for key in arguments if key not in self.arguments]
        if unknown:
            return [f"unknown argument(s) for action '{self.name}': {', '.join(sorted(unknown))}"]
        problems: list[str] = []
        for name, spec in self.arguments.items():
            problems.extend(spec.validate(arguments.get(name)))
        return problems


class ToolAdapter(ABC):
    """Base class for structured adapters.

    An adapter converts a validated action and argument dictionary into a
    :class:`CommandSpec`. It never executes commands itself and never accepts
    arbitrary shell fragments.
    """

    name: str = ""
    category: str = "system"
    description: str = ""
    documentation_source: str = ""

    def __init__(self, executable: Optional[str] = None) -> None:
        self._executable = executable

    @abstractmethod
    def executable(self) -> Optional[str]:
        """Return the absolute executable path, or None when unavailable."""

    @abstractmethod
    def actions(self) -> Mapping[str, ActionSpec]:
        """Return the supported structured actions."""

    @abstractmethod
    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        """Build a validated command specification for one action."""

    def documentation(self) -> str:
        return self.documentation_source or self.description

    def available(self) -> bool:
        path = self.executable()
        return bool(path) and Path(str(path)).exists()

    def risk_for(self, action: str) -> RiskLevel:
        spec = self.actions().get(action)
        return spec.risk if spec else RiskLevel.BLOCKED


# ---------------------------------------------------------------------------
# Argument helpers
# ---------------------------------------------------------------------------


def _arg(
    name: str,
    type: str = "string",
    required: bool = False,
    default: Any = None,
    description: str = "",
    **kwargs: Any,
) -> ArgumentSpec:
    return ArgumentSpec(name=name, type=type, required=required, default=default, description=description, **kwargs)


def string_arg(
    name: str,
    description: str = "",
    required: bool = False,
    default: Optional[str] = None,
    pattern: Optional[str] = None,
    **kwargs: Any,
) -> ArgumentSpec:
    return _arg(name, "string", required=required, default=default, description=description, pattern=pattern, **kwargs)


def path_arg(name: str, description: str = "", required: bool = True) -> ArgumentSpec:
    return _arg(name, "path", required=required, description=description)


def int_arg(name: str, description: str = "", required: bool = False, default: Optional[int] = None, **kwargs: Any) -> ArgumentSpec:
    return _arg(name, "int", required=required, default=default, description=description, **kwargs)


def bool_arg(name: str, description: str = "", default: bool = False) -> ArgumentSpec:
    return _arg(name, "bool", required=False, default=default, description=description)


def enum_arg(
    name: str,
    values: Sequence[str] = (),
    description: str = "",
    default: Optional[str] = None,
    allowed_values: Sequence[str] = (),
) -> ArgumentSpec:
    selected = list(values) or list(allowed_values)
    return _arg(name, "string", required=False, default=default, description=description, allowed_values=selected)


def _require(arguments: Mapping[str, Any], name: str) -> Any:
    value = arguments.get(name)
    if value is None:
        raise ValueError(f"missing required argument '{name}'")
    return value


def _optional(arguments: Mapping[str, Any], name: str, default: Any = None) -> Any:
    value = arguments.get(name)
    return default if value is None else value


def _string_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value]
    return [str(item) for item in value]
