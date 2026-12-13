"""Read-only system hardware and operating-system intelligence."""

from __future__ import annotations

import glob
import os
import platform
import shutil
import socket
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, List, Optional

from kalimind.system._base import Probe
from kalimind.utils.fs import read_text


@dataclass
class OperatingSystem:
    name: str
    version: str = ""
    id: str = ""
    pretty_name: str = ""
    kernel: str = ""
    architecture: str = ""
    is_kali: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "version": self.version,
            "id": self.id,
            "pretty_name": self.pretty_name,
            "kernel": self.kernel,
            "architecture": self.architecture,
            "is_kali": self.is_kali,
        }


@dataclass
class CPUInfo:
    model: str = "Unknown"
    cores: int = 0
    threads: int = 0
    architecture: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "cores": self.cores,
            "threads": self.threads,
            "architecture": self.architecture,
        }


@dataclass
class MemoryInfo:
    total_bytes: int = 0
    available_bytes: int = 0
    used_bytes: int = 0
    swap_total_bytes: int = 0
    swap_used_bytes: int = 0

    @property
    def used_percent(self) -> float:
        if self.total_bytes <= 0:
            return 0.0
        return round(100.0 * self.used_bytes / self.total_bytes, 1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "total_bytes": self.total_bytes,
            "available_bytes": self.available_bytes,
            "used_bytes": self.used_bytes,
            "used_percent": self.used_percent,
            "swap_total_bytes": self.swap_total_bytes,
            "swap_used_bytes": self.swap_used_bytes,
        }


@dataclass
class DiskInfo:
    mountpoint: str
    total_bytes: int = 0
    used_bytes: int = 0
    free_bytes: int = 0

    @property
    def used_percent(self) -> float:
        if self.total_bytes <= 0:
            return 0.0
        return round(100.0 * self.used_bytes / self.total_bytes, 1)

    def to_dict(self) -> dict[str, Any]:
        return {
            "mountpoint": self.mountpoint,
            "total_bytes": self.total_bytes,
            "used_bytes": self.used_bytes,
            "free_bytes": self.free_bytes,
            "used_percent": self.used_percent,
        }


@dataclass
class GPUInfo:
    present: bool = False
    vendor: str = "unknown"
    name: str = "Unknown"
    driver_version: str = ""
    memory_total_bytes: Optional[int] = None
    utilization_percent: Optional[float] = None
    compute_capability: str = ""
    source: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "present": self.present,
            "vendor": self.vendor,
            "name": self.name,
            "driver_version": self.driver_version,
            "memory_total_bytes": self.memory_total_bytes,
            "utilization_percent": self.utilization_percent,
            "compute_capability": self.compute_capability,
            "source": self.source,
        }


@dataclass
class ThermalZone:
    name: str
    temperature_celsius: Optional[float] = None

    def to_dict(self) -> dict[str, Any]:
        return {"name": self.name, "temperature_celsius": self.temperature_celsius}


@dataclass
class SystemInfo:
    os: OperatingSystem = field(default_factory=lambda: OperatingSystem(name="Unknown"))
    cpu: CPUInfo = field(default_factory=CPUInfo)
    memory: MemoryInfo = field(default_factory=MemoryInfo)
    disks: List[DiskInfo] = field(default_factory=list)
    gpu: GPUInfo = field(default_factory=GPUInfo)
    temperatures: List[ThermalZone] = field(default_factory=list)
    hostname: str = ""
    uptime_seconds: Optional[float] = None
    load_average: List[float] = field(default_factory=list)
    process_count: Optional[int] = None
    interfaces: List[str] = field(default_factory=list)
    gpu_vendor: str = "unknown"

    def to_dict(self) -> dict[str, Any]:
        return {
            "os": self.os.to_dict(),
            "cpu": self.cpu.to_dict(),
            "memory": self.memory.to_dict(),
            "disks": [disk.to_dict() for disk in self.disks],
            "gpu": self.gpu.to_dict(),
            "temperatures": [zone.to_dict() for zone in self.temperatures],
            "hostname": self.hostname,
            "uptime_seconds": self.uptime_seconds,
            "load_average": list(self.load_average),
            "process_count": self.process_count,
            "interfaces": list(self.interfaces),
            "gpu_vendor": self.gpu_vendor,
        }


def _os_release_path() -> Path:
    override = os.environ.get("KALIMIND_OS_RELEASE_PATH")
    if override:
        return Path(override)
    return Path("/etc/os-release")


def detect_os() -> OperatingSystem:
    """Detect the operating system from /etc/os-release (or a test override)."""

    os_release = _parse_os_release(read_text(_os_release_path(), max_bytes=64_000))
    os_id = os_release.get("ID", "")
    os_name = os_release.get("NAME", platform.system() or "Unknown")
    return OperatingSystem(
        name=os_name,
        version=os_release.get("VERSION_ID", os_release.get("VERSION", "")),
        id=os_id,
        pretty_name=os_release.get("PRETTY_NAME", os_name),
        kernel=os.uname().release if hasattr(os, "uname") else platform.release(),
        architecture=platform.machine(),
        is_kali=os_id.lower() == "kali",
    )


def is_supported_kali() -> bool:
    return detect_os().is_kali


def _parse_os_release(text: str) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        values[key.strip()] = value
    return values


def _parse_meminfo(text: str) -> dict[str, int]:
    values: dict[str, int] = {}
    for line in text.splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].endswith(":"):
            key = parts[0].rstrip(":")
            try:
                values[key] = int(parts[1]) * 1024
            except ValueError:
                continue
    return values


def _parse_cpuinfo(text: str) -> tuple[str, int, int]:
    model = "Unknown"
    processors = 0
    for line in text.splitlines():
        if line.startswith("model name"):
            model = line.split(":", 1)[1].strip()
        elif line.startswith("processor"):
            processors += 1
    return model, processors, processors


def _read_nvidia_version() -> str:
    path = Path("/proc/driver/nvidia/version")
    text = read_text(path, max_bytes=4096)
    for line in text.splitlines():
        if "Kernel Module" in line:
            return line.split()[-1]
    return ""


def _nvidia_gpu_info(probe: Probe) -> Optional[GPUInfo]:
    from kalimind.tools.adapters.hardware import HardwareAdapter

    try:
        adapter = HardwareAdapter()
        command = adapter.build_command("gpu", {})
        result = probe.run(command, timeout=10)
    except Exception:
        return None
    if result.exit_code != 0 or not result.stdout.strip():
        return None
    line = result.stdout.strip().splitlines()[0]
    parts = [part.strip() for part in line.split(",")]
    info = GPUInfo(present=True, vendor="nvidia", name=parts[0] if parts else "NVIDIA GPU", driver_version=parts[1] if len(parts) > 1 else "", source="nvidia-smi")
    if len(parts) > 2:
        try:
            info.memory_total_bytes = int(parts[2])
        except ValueError:
            pass
    if len(parts) > 3:
        try:
            info.utilization_percent = float(parts[3])
        except ValueError:
            pass
    return info


def _sysfs_gpu_info() -> GPUInfo:
    cards = sorted(glob.glob("/sys/class/drm/card*/device/vendor"))
    for path in cards:
        try:
            vendor_id = read_text(Path(path), max_bytes=64).strip()
        except OSError:
            continue
        vendor_map = {"0x10de": "nvidia", "0x8086": "intel", "0x1002": "amd"}
        vendor = vendor_map.get(vendor_id.lower(), "unknown")
        name = vendor.capitalize()
        if vendor == "intel":
            try:
                name = read_text(Path("/sys/class/drm/card0/device/product_name"), max_bytes=128).strip() or "Intel integrated graphics"
            except OSError:
                pass
        return GPUInfo(present=True, vendor=vendor, name=name, source="sysfs")
    return GPUInfo(present=False, vendor="unknown")


def _temperatures() -> List[ThermalZone]:
    zones: List[ThermalZone] = []
    for pattern in ("/sys/class/thermal/thermal_zone*/temp", "/sys/class/hwmon/hwmon*/temp*_input"):
        for path in sorted(glob.glob(pattern)):
            raw = read_text(Path(path), max_bytes=64).strip()
            try:
                value = round(float(raw) / 1000.0, 1)
            except ValueError:
                continue
            name = Path(path).parent.name
            zones.append(ThermalZone(name=name, temperature_celsius=value))
            if len(zones) >= 8:
                return zones
    return zones


def _mounts() -> List[DiskInfo]:
    disks: List[DiskInfo] = []
    seen = set()
    for line in read_text(Path("/proc/mounts"), max_bytes=512_000).splitlines():
        parts = line.split()
        if len(parts) < 4:
            continue
        mountpoint = parts[1].replace("\\040", " ")
        if mountpoint in seen or mountpoint.startswith(("/proc", "/sys", "/dev", "/run")):
            continue
        seen.add(mountpoint)
        try:
            usage = shutil.disk_usage(mountpoint)
        except OSError:
            continue
        disks.append(
            DiskInfo(
                mountpoint=mountpoint,
                total_bytes=usage.total,
                used_bytes=usage.used,
                free_bytes=usage.free,
            )
        )
    return disks


def _process_count() -> Optional[int]:
    try:
        return len([entry for entry in os.listdir("/proc") if entry.isdigit()])
    except OSError:
        return None


def collect() -> SystemInfo:
    """Collect a hardware snapshot without requiring elevated privileges."""

    probe = Probe()
    detected_os = detect_os()
    info = SystemInfo(
        os=detected_os,
        cpu=CPUInfo(architecture=platform.machine()),
        hostname=socket.gethostname(),
        uptime_seconds=_uptime(),
        load_average=list(os.getloadavg()) if hasattr(os, "getloadavg") else [],
        process_count=_process_count(),
    )
    cpuinfo = read_text(Path("/proc/cpuinfo"), max_bytes=1_000_000)
    model, processors, threads = _parse_cpuinfo(cpuinfo)
    info.cpu = CPUInfo(model=model, cores=max(1, processors), threads=threads, architecture=platform.machine())
    meminfo = _parse_meminfo(read_text(Path("/proc/meminfo"), max_bytes=64_000))
    total = meminfo.get("MemTotal", 0)
    available = meminfo.get("MemAvailable", meminfo.get("MemFree", 0))
    info.memory = MemoryInfo(
        total_bytes=total,
        available_bytes=available,
        used_bytes=max(0, total - available),
        swap_total_bytes=meminfo.get("SwapTotal", 0),
        swap_used_bytes=max(0, meminfo.get("SwapTotal", 0) - meminfo.get("SwapFree", 0)),
    )
    info.disks = _mounts()
    gpu = _nvidia_gpu_info(probe)
    if gpu is None:
        gpu = _sysfs_gpu_info()
    info.gpu = gpu
    info.temperatures = _temperatures()
    info.gpu_vendor = gpu.vendor
    try:
        info.interfaces = sorted({connection[1] for connection in socket.if_nameindex()})
    except OSError:
        info.interfaces = []
    return info


def _uptime() -> Optional[float]:
    try:
        return round(float(read_text(Path("/proc/uptime"), max_bytes=64).split()[0]), 1)
    except (ValueError, IndexError):
        return None
