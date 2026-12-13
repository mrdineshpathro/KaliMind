"""Human-readable system dashboard built on the console formatter."""

from __future__ import annotations

from typing import List, Optional

from kalimind.system.hardware import SystemInfo
from kalimind.ui.console import Console


def _human_bytes(value: int) -> str:
    units = ["B", "KiB", "MiB", "GiB", "TiB"]
    size = float(value)
    unit = units[0]
    for candidate in units:
        unit = candidate
        if size < 1024 or candidate == units[-1]:
            break
        size /= 1024
    return f"{size:.1f} {unit}"


class SystemDashboard:
    def __init__(self, console: Optional[Console] = None) -> None:
        self.console = console or Console()

    def render(self, info: SystemInfo) -> str:
        lines: List[str] = []
        lines.append(self.console.bold("Operating system"))
        self.console.table(
            ["Property", "Value"],
            [
                ["Distribution", info.os.pretty_name or info.os.name],
                ["Version", info.os.version or "unknown"],
                ["Kernel", info.os.kernel],
                ["Architecture", info.os.architecture],
                ["Hostname", info.hostname],
                ["Kali Linux", "yes" if info.os.is_kali else "no"],
            ],
            title=None,
        )
        lines.append("")
        lines.append(self.console.bold("CPU"))
        self.console.table(
            ["Property", "Value"],
            [
                ["Model", info.cpu.model],
                ["Cores", info.cpu.cores],
                ["Threads", info.cpu.threads],
            ],
        )
        lines.append("")
        lines.append(self.console.bold("Memory"))
        usage = info.memory.used_percent / 100.0
        lines.append(
            self.console.progress_bar(
                usage,
                label=f"{_human_bytes(info.memory.used_bytes)} / {_human_bytes(info.memory.total_bytes)}",
            )
        )
        lines.append("")
        lines.append(self.console.bold("GPU"))
        gpu = info.gpu
        self.console.table(
            ["Property", "Value"],
            [
                ["Detected", "yes" if gpu.present else "no"],
                ["Vendor", gpu.vendor],
                ["Model", gpu.name],
                ["Driver", gpu.driver_version or "n/a"],
                ["VRAM", _human_bytes(gpu.memory_total_bytes) if gpu.memory_total_bytes else "n/a"],
            ],
        )
        lines.append("")
        lines.append(self.console.bold("Storage"))
        if info.disks:
            self.console.table(
                ["Mount", "Size", "Used", "Free", "Use"],
                [
                    [
                        disk.mountpoint,
                        _human_bytes(disk.total_bytes),
                        _human_bytes(disk.used_bytes),
                        _human_bytes(disk.free_bytes),
                        f"{disk.used_percent:.1f}%",
                    ]
                    for disk in info.disks
                ],
            )
        else:
            lines.append("No mount information available.")
        lines.append("")
        lines.append(self.console.bold("Sensors"))
        if info.temperatures:
            self.console.table(
                ["Sensor", "Temperature"],
                [[zone.name, f"{zone.temperature_celsius:.1f} °C" if zone.temperature_celsius is not None else "n/a"] for zone in info.temperatures],
            )
        else:
            lines.append("No hwmon temperature sensors detected.")
        lines.append("")
        lines.append(self.console.bold("Load and uptime"))
        lines.append(
            f"Load average: {', '.join(f'{value:.2f}' for value in info.load_average) or 'n/a'} | "
            f"Uptime: {info.uptime_seconds if info.uptime_seconds is not None else 'n/a'} s | "
            f"Processes: {info.process_count if info.process_count is not None else 'n/a'}"
        )
        return "\n".join(lines)
