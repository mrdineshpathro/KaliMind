"""Read-only discovery of installed programs and documentation.

Discovery never executes discovered binaries and never authorises execution.
Programs without an adapter remain documentation-only in the registry.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from kalimind.utils.fs import read_text
from kalimind.utils.logging import get_logger

LOGGER = get_logger("discovery")

CATEGORY_HINTS: Dict[str, tuple[str, ...]] = {
    "package_management": ("apt", "apt-get", "apt-cache", "dpkg", "snap", "flatpak", "pip", "pip3"),
    "system_administration": ("systemctl", "service", "journalctl", "useradd", "usermod", "groupadd", "mount", "umount", "fdisk", "parted"),
    "hardware_diagnostics": ("lscpu", "lsblk", "lspci", "nvidia-smi", "sensors", "lsmem", "lshw", "dmidecode", "free", "htop", "btop"),
    "network_diagnostics": ("ip", "ss", "netstat", "ping", "traceroute", "dig", "nslookup", "getent", "iw", "iwconfig", "nft", "ufw", "firewall-cmd"),
    "file_management": ("ls", "cat", "head", "tail", "cp", "mv", "rm", "mkdir", "rmdir", "ln", "chmod", "chown", "find", "grep", "sed", "awk", "tar", "zip", "unzip", "file", "stat", "du", "df", "touch"),
    "software_development": ("git", "python3", "python", "pip3", "pytest", "gcc", "g++", "make", "cmake", "node", "npm", "cargo", "go"),
    "git_github": ("git", "gh"),
    "containers": ("docker", "podman", "kubectl", "nerdctl", "ctr"),
    "databases": ("sqlite3", "mysql", "psql", "redis-cli", "mongosh"),
    "media_processing": ("ffmpeg", "ffprobe", "sox", "convert", "magick"),
    "monitoring": ("ps", "pgrep", "top", "vmstat", "iostat", "sar", "uptime", "w", "watch"),
    "defensive_security": ("ufw", "nft", "aa-status", "fail2ban-client", "lynis", "chkrootkit", "rkhunter"),
    "digital_forensics": ("foremost", "binwalk", "sleuthkit", "tshark", "wireshark", "volatility", "autopsy"),
    "log_analysis": ("journalctl", "dmesg", "logrotate", "tail", "grep"),
}

KNOWN_VERSIONS: Dict[str, str] = {}


@dataclass
class DiscoveredTool:
    name: str
    path: str
    category: str
    description: str
    version: Optional[str] = None
    has_man_page: bool = False
    package: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "name": self.name,
            "path": self.path,
            "category": self.category,
            "description": self.description,
            "version": self.version,
            "has_man_page": self.has_man_page,
            "package": self.package,
        }


def classify(name: str) -> str:
    lowered = name.lower()
    for category, hints in CATEGORY_HINTS.items():
        for hint in hints:
            if lowered == hint or lowered.startswith(hint + "-") or lowered.startswith(hint + "_"):
                return category
    return "unknown"


def _dpkg_metadata() -> Dict[str, Dict[str, str]]:
    text = read_text(Path("/var/lib/dpkg/status"), max_bytes=10_000_000)
    packages: Dict[str, Dict[str, str]] = {}
    current: Optional[Dict[str, str]] = None
    for line in text.splitlines():
        if line.startswith("Package:"):
            if current is not None:
                packages[current.get("Package", "")] = current
            current = {"Package": line.split(":", 1)[1].strip()}
        elif current is not None and line.startswith(" ") and ":" in line:
            key, _, value = line.strip().partition(":")
            current[key.strip()] = value.strip()
    if current is not None:
        packages[current.get("Package", "")] = current
    return packages


def _man_page_exists(name: str) -> bool:
    return any(Path(directory).exists() for directory in (f"/usr/share/man/man1/{name}.1", f"/usr/share/man/man8/{name}.8"))


def _executable_files(directory: str) -> Iterable[Path]:
    try:
        entries = sorted(os.scandir(directory), key=lambda entry: entry.name)
    except OSError:
        return
    for entry in entries:
        try:
            if entry.is_file(follow_symlinks=False) and os.access(entry.path, os.X_OK):
                yield Path(entry.path)
        except OSError:
            continue


def discover_path_tools(path_value: Optional[str] = None) -> List[DiscoveredTool]:
    search_path = path_value if path_value is not None else os.environ.get("PATH", "")
    metadata = _dpkg_metadata()
    tools: Dict[str, DiscoveredTool] = {}
    for directory in [item for item in search_path.split(os.pathsep) if item]:
        for executable in _executable_files(directory):
            name = executable.name
            if not name or name.startswith("."):
                continue
            if name in tools:
                continue
            package = None
            version = None
            if name in metadata:
                package = name
                version = metadata[name].get("Version")
            tools[name] = DiscoveredTool(
                name=name,
                path=str(executable),
                category=classify(name),
                description="Discovered executable on PATH",
                version=version,
                has_man_page=_man_page_exists(name),
                package=package,
            )
    return sorted(tools.values(), key=lambda item: item.name)


def discover_packages() -> List[Dict[str, Any]]:
    metadata = _dpkg_metadata()
    return [
        {"name": name, "version": record.get("Version", ""), "status": record.get("Status", "")}
        for name, record in sorted(metadata.items())
    ]


def discover_man_pages() -> List[str]:
    names = {tool.name for tool in discover_path_tools()}
    return sorted(name for name in names if _man_page_exists(name))


def scan(tool_registry: Any = None) -> List[DiscoveredTool]:
    """Discover tools and optionally register them as documentation-only entries."""

    discovered = discover_path_tools()
    if tool_registry is not None:
        for tool in discovered:
            if tool_registry.has(tool.name) and tool_registry.get(tool.name).adapter is not None:
                continue
            tool_registry.register_discovered(
                tool.name,
                tool.path,
                category=tool.category,
                description=tool.description,
                version=tool.version,
            )
    return discovered


def package_count() -> int:
    return len(discover_packages())
