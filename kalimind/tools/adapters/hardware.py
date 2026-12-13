"""Hardware diagnostic adapters."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase, resolve_executable
from kalimind.tools.registry import ToolArgumentError
from kalimind.tools.schemas import ActionSpec, int_arg


class HardwareAdapter(AdapterBase):
    name = "hardware"
    category = "hardware"
    description = "Read-only hardware diagnostics (NVIDIA, PCI, CPU, memory, sensors, block devices)."

    def __init__(self) -> None:
        super().__init__(resolve_executable("nvidia-smi", "lspci", "lscpu", "free", "sensors"))

    def executable(self):
        return self._executable

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "gpu": ActionSpec(
                "gpu",
                "Query NVIDIA GPU model, driver version, memory and utilisation.",
                arguments={
                    "timeout": int_arg("timeout", "Seconds to wait for the query.", default=10),
                },
            ),
            "pci_devices": ActionSpec("pci_devices", "List PCI devices and their kernel driver."),
            "cpu": ActionSpec("cpu", "Show CPU model, topology and flags."),
            "memory": ActionSpec("memory", "Show memory totals and usage."),
            "sensors": ActionSpec("sensors", "Read available temperature sensors."),
            "block_devices": ActionSpec("block_devices", "List block devices and partitions."),
            "memory_map": ActionSpec("memory_map", "Show physical memory map summary."),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        if action == "gpu":
            executable = self._resolve("nvidia-smi")
            timeout = arguments.get("timeout")
            return self._build(
                executable,
                [
                    "--query-gpu=name,driver_version,memory.total,utilization.gpu,utilization.memory",
                    "--format=csv,noheader,nounits",
                ],
                risk=RiskLevel.LOW,
                purpose="Query NVIDIA GPU state",
                action=action,
                timeout=float(timeout) if timeout else None,
            )
        if action == "pci_devices":
            executable = self._resolve("lspci")
            return self._build(executable, ["-nnk"], risk=RiskLevel.LOW, purpose="List PCI devices", action=action)
        if action == "cpu":
            executable = self._resolve("lscpu")
            return self._build(executable, ["-e"], risk=RiskLevel.LOW, purpose="Read CPU information", action=action)
        if action == "memory":
            executable = self._resolve("free")
            return self._build(executable, ["-h"], risk=RiskLevel.LOW, purpose="Read memory usage", action=action)
        if action == "sensors":
            executable = self._resolve("sensors")
            return self._build(executable, [], risk=RiskLevel.LOW, purpose="Read temperature sensors", action=action)
        if action == "block_devices":
            executable = self._resolve("lsblk")
            return self._build(executable, ["-o", "NAME,SIZE,TYPE,MOUNTPOINT"], risk=RiskLevel.LOW, purpose="List block devices", action=action)
        if action == "memory_map":
            executable = self._resolve("lsmem")
            return self._build(executable, ["--summary"], risk=RiskLevel.LOW, purpose="Summarise memory map", action=action)
        raise ToolArgumentError(f"Unsupported hardware action: {action}")

    def documentation(self) -> str:
        return self.description + ". nvidia-smi and lspci are used only when installed."


class LspciAdapter(AdapterBase):
    name = "lspci"
    category = "hardware"
    description = "List PCI devices and kernel drivers."
    documentation_source = "man lspci"

    def __init__(self) -> None:
        super().__init__(resolve_executable("lspci"))

    def executable(self):
        return self._executable

    def actions(self) -> Mapping[str, ActionSpec]:
        return {"list": ActionSpec("list", "List PCI devices with numeric IDs and kernel drivers.")}

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        return self._build(self._resolve("lspci"), ["-nnk"], risk=RiskLevel.LOW, purpose="List PCI devices", action=action)

    def documentation(self) -> str:
        return "lspci -nnk"


class SensorsAdapter(AdapterBase):
    name = "sensors"
    category = "hardware"
    description = "Read hardware temperature sensors."
    documentation_source = "man sensors"

    def __init__(self) -> None:
        super().__init__(resolve_executable("sensors"))

    def executable(self):
        return self._executable

    def actions(self) -> Mapping[str, ActionSpec]:
        return {"read": ActionSpec("read", "Read temperature, fan and voltage sensors.")}

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        return self._build(self._resolve("sensors"), [], risk=RiskLevel.LOW, purpose="Read sensors", action=action)

    def documentation(self) -> str:
        return "sensors"


class LsblkAdapter(AdapterBase):
    name = "lsblk"
    category = "hardware"
    description = "List block devices and partitions."
    documentation_source = "man lsblk"

    def __init__(self) -> None:
        super().__init__(resolve_executable("lsblk"))

    def executable(self):
        return self._executable

    def actions(self) -> Mapping[str, ActionSpec]:
        return {"list": ActionSpec("list", "List block devices, sizes, types and mount points.")}

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        return self._build(self._resolve("lsblk"), ["-o", "NAME,SIZE,TYPE,MOUNTPOINT"], risk=RiskLevel.LOW, purpose="List block devices", action=action)

    def documentation(self) -> str:
        return "lsblk -o NAME,SIZE,TYPE,MOUNTPOINT"


class LscpuAdapter(AdapterBase):
    name = "lscpu"
    category = "hardware"
    description = "Show CPU architecture, topology and features."
    documentation_source = "man lscpu"

    def __init__(self) -> None:
        super().__init__(resolve_executable("lscpu"))

    def executable(self):
        return self._executable

    def actions(self) -> Mapping[str, ActionSpec]:
        return {"show": ActionSpec("show", "Show CPU details.")}

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        return self._build(self._resolve("lscpu"), [], risk=RiskLevel.LOW, purpose="Read CPU information", action=action)

    def documentation(self) -> str:
        return "lscpu"


class FreeAdapter(AdapterBase):
    name = "free"
    category = "hardware"
    description = "Show memory and swap usage."
    documentation_source = "man free"

    def __init__(self) -> None:
        super().__init__(resolve_executable("free"))

    def executable(self):
        return self._executable

    def actions(self) -> Mapping[str, ActionSpec]:
        return {"show": ActionSpec("show", "Show memory and swap usage in human-readable units.")}

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        return self._build(self._resolve("free"), ["-h"], risk=RiskLevel.LOW, purpose="Read memory usage", action=action)

    def documentation(self) -> str:
        return "free -h"
