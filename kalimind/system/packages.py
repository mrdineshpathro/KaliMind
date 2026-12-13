"""Read-only package inventory helpers."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from kalimind.system._base import Probe


@dataclass
class PackageSummary:
    installed_count: int = 0
    upgradable: Optional[List[str]] = None

    def __post_init__(self) -> None:
        if self.upgradable is None:
            self.upgradable = []

    def to_dict(self) -> dict[str, Any]:
        return {"installed_count": self.installed_count, "upgradable": list(self.upgradable or [])}


@dataclass
class PackageStatus:
    package: str
    installed: bool = False
    version: str = ""
    status: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "package": self.package,
            "installed": self.installed,
            "version": self.version,
            "status": self.status,
        }


def _parse_status_file(text: str) -> Dict[str, Dict[str, str]]:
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


def installed_packages() -> Dict[str, Dict[str, str]]:
    text = Path("/var/lib/dpkg/status").read_text(encoding="utf-8", errors="replace")
    return _parse_status_file(text)


def package_status(package: str) -> PackageStatus:
    packages = installed_packages()
    record = packages.get(package)
    if record is None:
        return PackageStatus(package=package, installed=False)
    return PackageStatus(
        package=package,
        installed=record.get("Status", "").startswith("install ok installed"),
        version=record.get("Version", ""),
        status=record.get("Status", ""),
    )


def available_upgrades(probe: Optional[Probe] = None) -> List[str]:
    probe = probe or Probe()
    from kalimind.tools.adapters.packages import PackagesAdapter

    adapter = PackagesAdapter()
    result = probe.run(adapter.build_command("simulate_upgrade", {}))
    packages: List[str] = []
    for line in result.stdout.splitlines():
        line = line.strip()
        if line.startswith("Inst ") and "->" in line:
            left = line[len("Inst "):].split("->")[0].strip()
            if left:
                packages.append(left)
    return packages


def summary() -> PackageSummary:
    packages = installed_packages()
    count = sum(
        1
        for record in packages.values()
        if record.get("Status", "").startswith("install ok installed")
    )
    return PackageSummary(installed_count=count, upgradable=available_upgrades())


def count() -> int:
    return summary().installed_count
