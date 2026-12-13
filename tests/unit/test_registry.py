"""Tool-registry and alias tests."""

from __future__ import annotations

from kalimind.tools.bootstrap import build_default_registry
from kalimind.tools.registry import ToolRegistry


def test_registry_registers_builtin_adapters() -> None:
    registry = build_default_registry()
    names = registry.tool_names()
    for expected in ("packages", "network", "files", "git", "security"):
        assert expected in names


def test_aliases_resolve_case_insensitively() -> None:
    registry = build_default_registry()
    assert registry.get("apt-get").name == "packages"
    assert registry.get("APT-GET").name == "packages"
    assert registry.has("dpkg") is True
    assert "docker" in registry
    assert registry.resolve_alias("apt-get") == "packages"


def test_alias_search_finds_canonical_tool() -> None:
    registry = build_default_registry()
    matches = registry.search("apt-get")
    assert any(tool.name == "packages" for tool in matches)


def test_packages_actions_are_registered() -> None:
    registry = build_default_registry()
    tool = registry.get("apt-get")
    assert tool is not None
    for action in ("search", "install", "simulate_install", "remove"):
        assert action in tool.actions()


def test_build_command_uses_structured_arguments() -> None:
    registry = build_default_registry()
    command = registry.build_command("apt-get", "search", {"query": "nmap"})
    assert command.tool == "packages"
    assert command.action == "search"
    assert "nmap" in command.arguments


def test_unknown_tool_returns_none() -> None:
    registry = ToolRegistry()
    assert registry.get("missing-tool") is None
    assert registry.has("missing-tool") is False


def test_register_and_unregister() -> None:
    registry = ToolRegistry()
    assert registry.tool_names() == []
