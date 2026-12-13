"""Plugin discovery and lifecycle tests."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from kalimind.plugins.base import validate_manifest
from kalimind.plugins.manager import PluginManager
from kalimind.tools.bootstrap import build_default_registry


def write_plugin(directory: Path, manifest: dict, module: str) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "plugin.json").write_text(json.dumps(manifest), encoding="utf-8")
    (directory / "plugin.py").write_text(module, encoding="utf-8")
    return directory


def test_manifest_validation_rejects_unknown_permissions() -> None:
    with pytest.raises(ValueError):
        validate_manifest({"name": "demo", "version": "1.0.0", "permissions": ["root:everything"]})


def test_discovery_rejects_invalid_manifest(tmp_path) -> None:
    write_plugin(tmp_path / "bad", {"name": "bad", "version": "nope"}, "x = 1")
    manager = PluginManager(tmp_path)
    assert manager.discover() == []


def test_enable_registers_adapter(tmp_path) -> None:
    module = """
from kalimind.plugins.base import Plugin
from kalimind.tools.adapters.common import AdapterBase
from kalimind.tools.schemas import ActionSpec, string_arg


class DemoAdapter(AdapterBase):
    name = "demo"
    category = "demo"
    description = "Demo adapter"
    documentation_source = "demo"

    def executable(self):
        return None

    def actions(self):
        return {"echo": ActionSpec("echo", "Echo", arguments={"text": string_arg("text", "Text", required=True)})}

    def build_command(self, action, arguments):
        return self._build("/bin/echo", [arguments["text"]], risk=RiskLevel.LOW, purpose="Echo", action=action)


class DemoPlugin(Plugin):
    def register_adapters(self, registry):
        registry.register(DemoAdapter())


def create_plugin(manifest):
    return DemoPlugin(manifest)
"""
    module = module.replace("RiskLevel", "RiskLevel")
    # Import RiskLevel explicitly in the generated module.
    module = module.replace("from kalimind.plugins.base import Plugin", "from kalimind.plugins.base import Plugin\nfrom kalimind.security.policy import RiskLevel")
    write_plugin(
        tmp_path / "demo",
        {"name": "demo", "version": "1.0.0", "permissions": ["tools:execute"]},
        module,
    )
    manager = PluginManager(tmp_path)
    manager.discover()
    registry = build_default_registry()
    loaded = manager.enable("demo")
    loaded.plugin.register_adapters(registry)
    assert registry.has("demo") is True
    assert registry.get("demo").available() is False
    assert manager.disable("demo") is True


def test_disable_unloads_plugin(tmp_path) -> None:
    module = """
from kalimind.plugins.base import Plugin

class DemoPlugin(Plugin):
    def on_unload(self):
        self.unloaded = True

def create_plugin(manifest):
    return DemoPlugin(manifest)
"""
    write_plugin(tmp_path / "demo", {"name": "demo", "version": "1.0.0"}, module)
    manager = PluginManager(tmp_path)
    manager.discover()
    manager.enable("demo")
    assert manager.disable("demo") is True
    plugin = manager.plugins["demo"]
    assert plugin.plugin is None
    assert plugin.manifest.enabled is False
