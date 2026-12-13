"""Container runtime adapters (Docker and Podman)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase
from kalimind.tools.registry import ToolArgumentError
from kalimind.tools.schemas import ActionSpec, int_arg, string_arg


class ContainerAdapter(AdapterBase):
    name = "containers"
    category = "containers"
    description = "Inspect and manage Docker/Podman containers through fixed actions."
    documentation_source = "man docker, man podman"

    def __init__(self) -> None:
        super().__init__()

    def executable(self):
        return None

    def available(self) -> bool:
        from kalimind.tools.adapters.common import resolve_executable

        return resolve_executable("docker") is not None or resolve_executable("podman") is not None

    def _runtime(self) -> str:
        return self._resolve("docker", "podman")

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "version": ActionSpec("version", "Show the container runtime version."),
            "info": ActionSpec("info", "Show runtime daemon information."),
            "list": ActionSpec("list", "List running containers."),
            "images": ActionSpec("images", "List local images."),
            "inspect": ActionSpec("inspect", "Show detailed container metadata.", arguments={"container": string_arg("container", "Container name or ID.", required=True)}),
            "logs": ActionSpec("logs", "Show the tail of a container's log.", arguments={"container": string_arg("container", "Container name or ID.", required=True), "lines": int_arg("lines", "Number of log lines.", default=100)}),
            "start": ActionSpec("start", "Start a container.", arguments={"container": string_arg("container", "Container name or ID.", required=True)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "stop": ActionSpec("stop", "Stop a container.", arguments={"container": string_arg("container", "Container name or ID.", required=True)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "restart": ActionSpec("restart", "Restart a container.", arguments={"container": string_arg("container", "Container name or ID.", required=True)}, risk=RiskLevel.HIGH, requires_sudo=True),
            "compose_ps": ActionSpec("compose_ps", "List Compose projects.", arguments={"project": string_arg("project", "Optional Compose project name.", default=None)}),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        executable = self._runtime()
        if action == "version":
            return self._build(executable, ["version"], risk=RiskLevel.LOW, purpose="Show runtime version", action=action)
        if action == "info":
            return self._build(executable, ["info"], risk=RiskLevel.LOW, purpose="Show runtime information", action=action)
        if action == "list":
            return self._build(executable, ["ps"], risk=RiskLevel.LOW, purpose="List containers", action=action)
        if action == "images":
            return self._build(executable, ["images"], risk=RiskLevel.LOW, purpose="List images", action=action)
        if action == "inspect":
            return self._build(executable, ["inspect", str(arguments["container"])], risk=RiskLevel.LOW, purpose="Inspect container", action=action)
        if action == "logs":
            lines = int(arguments.get("lines", 100) or 100)
            return self._build(executable, ["logs", "--tail", str(lines), str(arguments["container"])], risk=RiskLevel.LOW, purpose="Read container logs", action=action)
        if action in {"start", "stop", "restart"}:
            return self._build(executable, [action, str(arguments["container"])], risk=RiskLevel.HIGH, sudo=True, purpose=f"{action} container", action=action)
        if action == "compose_ps":
            command = ["compose", "ps"]
            if arguments.get("project"):
                command.extend(["-p", str(arguments["project"])])
            return self._build(executable, command, risk=RiskLevel.LOW, purpose="List Compose projects", action=action)
        raise ToolArgumentError(f"Unsupported containers action: {action}")

    def documentation(self) -> str:
        return "docker/podman version, info, ps, images, inspect and logs are read-only; start/stop/restart require approval."
