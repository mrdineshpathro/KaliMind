"""Construct the default tool registry with all built-in adapters."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Optional

from kalimind.tools.discovery import scan
from kalimind.tools.registry import ToolRegistry
from kalimind.utils.logging import get_logger

LOGGER = get_logger("bootstrap")


def build_default_registry(config: Optional[Mapping[str, Any]] = None, *, discover: bool = True) -> ToolRegistry:
    """Register every built-in adapter and optionally documentation-only discoveries."""

    registry = ToolRegistry()
    adapter_factories = [
        ("system", lambda: __import__("kalimind.tools.adapters.system", fromlist=["SystemAdapter"]).SystemAdapter()),
        ("hardware", lambda: __import__("kalimind.tools.adapters.hardware", fromlist=["HardwareAdapter"]).HardwareAdapter()),
        ("lspci", lambda: __import__("kalimind.tools.adapters.hardware", fromlist=["LspciAdapter"]).LspciAdapter()),
        ("sensors", lambda: __import__("kalimind.tools.adapters.hardware", fromlist=["SensorsAdapter"]).SensorsAdapter()),
        ("lsblk", lambda: __import__("kalimind.tools.adapters.hardware", fromlist=["LsblkAdapter"]).LsblkAdapter()),
        ("lscpu", lambda: __import__("kalimind.tools.adapters.hardware", fromlist=["LscpuAdapter"]).LscpuAdapter()),
        ("free", lambda: __import__("kalimind.tools.adapters.hardware", fromlist=["FreeAdapter"]).FreeAdapter()),
        ("processes", lambda: __import__("kalimind.tools.adapters.processes", fromlist=["ProcessAdapter"]).ProcessAdapter()),
        ("files", lambda: __import__("kalimind.tools.adapters.files", fromlist=["FilesAdapter"]).FilesAdapter()),
        ("packages", lambda: __import__("kalimind.tools.adapters.packages", fromlist=["PackagesAdapter"]).PackagesAdapter()),
        ("network", lambda: __import__("kalimind.tools.adapters.network", fromlist=["NetworkAdapter"]).NetworkAdapter()),
        ("firewall", lambda: __import__("kalimind.tools.adapters.network", fromlist=["FirewallAdapter"]).FirewallAdapter()),
        ("services", lambda: __import__("kalimind.tools.adapters.services", fromlist=["ServiceAdapter"]).ServiceAdapter()),
        ("journalctl", lambda: __import__("kalimind.tools.adapters.services", fromlist=["JournalAdapter"]).JournalAdapter()),
        ("containers", lambda: __import__("kalimind.tools.adapters.containers", fromlist=["ContainerAdapter"]).ContainerAdapter()),
        ("git", lambda: __import__("kalimind.tools.adapters.git", fromlist=["GitAdapter"]).GitAdapter()),
        ("security", lambda: __import__("kalimind.tools.adapters.security", fromlist=["SecurityAdapter"]).SecurityAdapter()),
        ("python3", lambda: __import__("kalimind.tools.adapters.development", fromlist=["PythonAdapter"]).PythonAdapter()),
    ]
    for name, factory in adapter_factories:
        try:
            adapter = factory()
            registry.register(adapter)
        except Exception as exc:
            LOGGER.debug("Adapter %s could not be registered: %s", name, exc)
    aliases = {
        "apt": "packages",
        "apt-get": "packages",
        "apt-cache": "packages",
        "dpkg": "packages",
        "systemctl": "services",
        "service": "services",
        "docker": "containers",
        "podman": "containers",
        "python": "python3",
        "python3": "python3",
        "ip": "network",
        "ss": "network",
        "ping": "network",
        "getent": "network",
        "nvidia-smi": "hardware",
        "lspci": "lspci",
        "lscpu": "lscpu",
        "free": "free",
        "sensors": "sensors",
        "lsblk": "lsblk",
        "ps": "processes",
        "pgrep": "processes",
        "ls": "files",
        "cat": "files",
        "head": "files",
        "tail": "files",
        "find": "files",
        "grep": "files",
        "ufw": "firewall",
        "nft": "firewall",
        "docker-compose": "containers",
    }
    for alias, target in aliases.items():
        try:
            registry.register_alias(alias, target)
        except Exception as exc:
            LOGGER.debug("Alias %s -> %s failed: %s", alias, target, exc)
    if discover and bool((config or {}).get("tools", {}).get("discovery_on_start", True)):
        try:
            discovered = scan(registry)
            LOGGER.debug("Discovered %d executables as documentation-only", len(discovered))
        except Exception as exc:
            LOGGER.debug("Tool discovery failed: %s", exc)
    return registry
