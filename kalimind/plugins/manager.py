"""Plugin discovery, validation and lifecycle management.

Plugins are disabled by default and are never downloaded or executed
automatically. Enabling a plugin imports a user-installed module and registers
its adapters through the central registry; the central policy engine remains
authoritative.
"""

from __future__ import annotations

import importlib
import importlib.util
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from types import ModuleType
from typing import Any, Dict, List, Optional

from kalimind.plugins.base import Plugin, PluginManifest, validate_manifest
from kalimind.utils.fs import atomic_write_text, read_text
from kalimind.utils.logging import get_logger
from kalimind.utils.paths import plugins_dir

LOGGER = get_logger("plugins")


@dataclass
class LoadedPlugin:
    manifest: PluginManifest
    module: Optional[ModuleType] = None
    plugin: Optional[Plugin] = None
    path: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return self.manifest.to_dict()


class PluginManager:
    def __init__(self, directory: Optional[str | Path] = None) -> None:
        self.directory = Path(directory).expanduser() if directory else plugins_dir()
        self.plugins: Dict[str, LoadedPlugin] = {}
        self._adapters: List[Any] = []

    def ensure_directory(self) -> Path:
        self.directory.mkdir(parents=True, exist_ok=True)
        return self.directory

    def discover(self) -> List[LoadedPlugin]:
        self.ensure_directory()
        discovered: List[LoadedPlugin] = []
        for path in sorted(self.directory.iterdir()):
            if not path.is_dir():
                continue
            manifest_path = path / "plugin.json"
            if not manifest_path.exists():
                manifest_path = path / "kalimind_plugin.yaml"
            if not manifest_path.exists():
                manifest_path = path / "kalimind_plugin.yml"
            if not manifest_path.exists():
                continue
            try:
                raw = _read_manifest(manifest_path)
                manifest = validate_manifest(raw, source=str(path))
                loaded = LoadedPlugin(manifest=manifest, path=str(path))
                self.plugins[manifest.name] = loaded
                discovered.append(loaded)
            except Exception as exc:
                LOGGER.warning("Rejected plugin manifest %s: %s", manifest_path, exc)
        return discovered

    def list_plugins(self) -> List[LoadedPlugin]:
        return sorted(self.plugins.values(), key=lambda item: item.manifest.name)

    def enable(self, name: str) -> LoadedPlugin:
        plugin = self.plugins.get(name)
        if plugin is None:
            raise KeyError(f"Unknown plugin: {name}")
        if plugin.plugin is not None:
            return plugin
        module = self._import_module(plugin)
        plugin.module = module
        factory = getattr(module, "create_plugin", None)
        if callable(factory):
            instance = factory(plugin.manifest)
            if isinstance(instance, Plugin):
                plugin.plugin = instance
                instance.on_load()
        else:
            base_plugin = getattr(module, "Plugin", None)
            if isinstance(base_plugin, type) and issubclass(base_plugin, Plugin):
                instance = base_plugin(plugin.manifest)
                plugin.plugin = instance
                instance.on_load()
        plugin.manifest.enabled = True
        self._persist_enabled(name, True)
        return plugin

    def disable(self, name: str) -> bool:
        plugin = self.plugins.get(name)
        if plugin is None:
            return False
        if plugin.plugin is not None:
            try:
                plugin.plugin.on_unload()
            except Exception as exc:
                LOGGER.warning("Plugin %s unload hook failed: %s", name, exc)
            plugin.plugin = None
        plugin.manifest.enabled = False
        self._persist_enabled(name, False)
        return True

    def load_enabled(self, registry: Any = None) -> List[LoadedPlugin]:
        loaded: List[LoadedPlugin] = []
        for plugin in self.list_plugins():
            if plugin.manifest.enabled:
                try:
                    loaded.append(self.enable(plugin.manifest.name))
                    if registry is not None and plugin.plugin is not None:
                        plugin.plugin.register_adapters(registry)
                except Exception as exc:
                    LOGGER.warning("Could not load enabled plugin %s: %s", plugin.manifest.name, exc)
        return loaded

    def register_adapter(self, adapter: Any) -> None:
        self._adapters.append(adapter)

    def _import_module(self, plugin: LoadedPlugin) -> ModuleType:
        if not plugin.path:
            raise ImportError("plugin path is missing")
        module_name = f"kalimind_plugin_{plugin.manifest.name.replace('-', '_').replace('.', '_')}"
        init_path = Path(plugin.path) / "__init__.py"
        if init_path.exists():
            spec = importlib.util.spec_from_file_location(module_name, str(init_path), submodule_search_locations=[plugin.path])
        else:
            entry = Path(plugin.path) / (plugin.manifest.entry_point or "plugin.py")
            if not entry.exists():
                raise ImportError(f"plugin entry point not found: {entry}")
            spec = importlib.util.spec_from_file_location(module_name, str(entry))
        if spec is None or spec.loader is None:
            raise ImportError(f"unable to import plugin from {plugin.path}")
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        try:
            spec.loader.exec_module(module)
        except Exception:
            sys.modules.pop(module_name, None)
            raise
        return module

    def _persist_enabled(self, name: str, enabled: bool) -> None:
        state_path = self.directory / ".state.json"
        state: Dict[str, bool] = {}
        if state_path.exists():
            try:
                raw = json.loads(read_text(state_path))
                if isinstance(raw, dict):
                    state = {str(key): bool(value) for key, value in raw.items()}
            except (ValueError, OSError):
                state = {}
        state[name] = enabled
        try:
            atomic_write_text(state_path, json.dumps(state, indent=2) + "\n")
        except OSError:
            LOGGER.debug("Could not persist plugin state")


def _read_manifest(path: Path) -> Dict[str, Any]:
    text = read_text(path)
    if path.suffix.lower() == ".json":
        data = json.loads(text)
        if not isinstance(data, dict):
            raise ValueError("plugin.json must contain a JSON object")
        return data
    try:
        import yaml

        data = yaml.safe_load(text)
    except ImportError as exc:
        raise ValueError("YAML plugin manifests require PyYAML; use plugin.json") from exc
    if not isinstance(data, dict):
        raise ValueError("plugin manifest must be a mapping")
    return data
