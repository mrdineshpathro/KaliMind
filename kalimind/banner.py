"""ASCII startup banner and dynamic system information."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Optional

from kalimind.ui.console import Console

ART = r"""
    ____  _     _       ____ ___   ____ _     _
   / ___|| |   | |     / ___/ _ \ / ___| |   |
  | |    | |   | |    | |  | | | | |   | |   |
  | |    | |___| |___ | |__| |_| | |___| |___|
   \____|_____|_____|____|\___/ \____|_____|_____|
"""

TITLE = "KALIMIND AI"
SUBTITLE = "LOCAL AUTONOMOUS TERMINAL INTELLIGENCE"


def _fit(text: str, width: int) -> str:
    return text if len(text) <= width else text[: max(0, width - 1)] + "…"


def render_banner(
    info: Mapping[str, Any],
    *,
    console: Optional[Console] = None,
    color: bool = True,
    width: int = 80,
) -> str:
    """Build the startup banner including dynamic runtime information."""

    console = console or Console(color_mode="always" if color else "never")
    width = max(40, min(width, 120))
    lines: list[str] = []
    for art_line in ART.strip("\n").splitlines():
        lines.append(console.accent(_fit(art_line, width)).rstrip())
    lines.append("")
    lines.append(console.bold(_fit(TITLE, width)))
    lines.append(console.primary(_fit(SUBTITLE, width)))
    lines.append("")
    lines.append(console.primary(_fit("Developer: Dinesh Pathro", width)))
    lines.append(console.primary(_fit("GitHub: https://github.com/mrdineshpathro", width)))
    lines.append(console.primary(_fit("Instagram: https://www.instagram.com/mr_dineshpatro", width)))
    lines.append(console.primary(_fit("Support: https://buymeacoffee.com/mrdineshpathro", width)))
    lines.append("")
    details = [
        ("Version", info.get("version", "unknown")),
        ("Operating system", info.get("os", "unknown")),
        ("Kernel", info.get("kernel", "unknown")),
        ("Username", info.get("username", "unknown")),
        ("CPU", info.get("cpu", "unknown")),
        ("RAM", info.get("ram", "unknown")),
        ("GPU", info.get("gpu", "not detected")),
        ("AI model", info.get("model", "not selected")),
        ("Execution mode", info.get("mode", "interactive")),
        ("Internet", info.get("internet", "unknown")),
        ("Memory database", info.get("memory", "unknown")),
        ("Tool registry", info.get("tools", "unknown")),
    ]
    for label, value in details:
        lines.append(f"{label + ':':<18}{_fit(str(value), width - 18)}")
    return "\n".join(lines)


def collect_banner_info(
    *,
    version: str,
    model: Optional[str],
    mode: str,
    console: Console,
    system_info: Optional[Any] = None,
) -> dict[str, Any]:
    from kalimind.system.hardware import collect
    from kalimind.system.network import NetworkInspector

    info = system_info or collect()
    try:
        network = NetworkInspector().inspect()
        internet = "reachable" if network.default_gateway else "offline or local-only"
        try:
            socket_ok = NetworkInspector().connectivity(timeout=1.0)
            internet = "reachable" if socket_ok else "no external connectivity"
        except Exception:
            pass
    except Exception:
        internet = "unknown"
    cpu = info.cpu.model
    if len(cpu) > 42:
        cpu = cpu[:39] + "..."
    gpu = info.gpu.name if info.gpu.present else "not detected"
    if info.gpu.vendor == "nvidia" and info.gpu.driver_version:
        gpu = f"{gpu} ({info.gpu.driver_version})"
    return {
        "version": version,
        "os": info.os.pretty_name or info.os.name,
        "kernel": info.os.kernel,
        "username": os_get_username(),
        "cpu": cpu,
        "ram": f"{info.memory.total_bytes / (1024 ** 3):.1f} GiB",
        "gpu": gpu,
        "model": model or "none selected",
        "mode": mode,
        "internet": internet,
        "memory": "ready",
        "tools": "registry loaded",
    }


def os_get_username() -> str:
    import getpass

    try:
        return getpass.getuser()
    except Exception:
        return "unknown"
