"""Controlled privilege elevation.

Design rules enforced here:

* The application itself never runs as root.
* Sudo passwords are never stored, logged or written to disk.
* Privileged commands are fixed, validated command specifications; the model
  can never inject shell fragments or substitute executables.
* A password is used at most once per invocation and cleared immediately.
"""

from __future__ import annotations

import getpass
import os
import shutil
import subprocess
from typing import Callable, Optional

from kalimind.security.policy import CommandSpec


class SudoUnavailableError(RuntimeError):
    """Raised when elevation cannot be performed safely."""


class SudoBroker:
    def __init__(
        self,
        password_provider: Optional[Callable[[], str]] = None,
        runner: Optional[Callable[..., subprocess.CompletedProcess[str]]] = None,
    ) -> None:
        self._password_provider = password_provider or (lambda: getpass.getpass("sudo password: "))
        self._runner = runner or subprocess.run
        self.sudo_path = shutil.which("sudo")
        self._password_prompt_count = 0

    def available(self) -> bool:
        return self.sudo_path is not None

    def has_cached_credentials(self, timeout: float = 5.0) -> bool:
        if not self.available():
            return False
        try:
            executable = self.sudo_path
            if executable is None:  # pragma: no cover - guarded by available()
                return False
            result = subprocess.run(
                [executable, "-n", "true"],
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            return result.returncode == 0
        except (OSError, subprocess.SubprocessError):
            return False

    def request_password(self) -> str:
        self._password_prompt_count += 1
        password = self._password_provider()
        if not password:
            raise SudoUnavailableError("No sudo password was provided")
        return password

    def build_elevated_spec(self, spec: CommandSpec) -> CommandSpec:
        """Wrap a validated spec in sudo without ever concatenating a shell string."""

        if spec.requires_sudo:
            raise SudoUnavailableError("Command is already marked as privileged")
        if not spec.executable:
            raise SudoUnavailableError("Cannot elevate an empty command")
        sudo_executable = self.sudo_path or "/usr/bin/sudo"
        if not sudo_executable:
            raise SudoUnavailableError("sudo executable could not be resolved")
        if self.has_cached_credentials():
            arguments = [sudo_executable, "-n", "--", spec.executable, *spec.arguments]
        return CommandSpec(
                executable=sudo_executable,
                arguments=tuple(arguments[1:]),
                working_directory=spec.working_directory,
                purpose=f"Elevated: {spec.purpose}",
                risk=spec.risk,
                requires_sudo=True,
                timeout=spec.timeout,
                action=spec.action,
                tool=spec.tool,
                network=spec.network,
                allow_stdin=False,
                metadata={**spec.metadata, "elevated": True, "sudo_noninteractive": True},
            )
        arguments = [sudo_executable, "-S", "-p", "", "--", spec.executable, *spec.arguments]
        return CommandSpec(
            executable=sudo_executable,
            arguments=tuple(arguments[1:]),
            working_directory=spec.working_directory,
            purpose=f"Elevated: {spec.purpose}",
            risk=spec.risk,
            requires_sudo=True,
            timeout=spec.timeout,
            action=spec.action,
            tool=spec.tool,
            network=spec.network,
            allow_stdin=True,
            metadata={**spec.metadata, "elevated": True, "sudo_password_stdin": True},
        )

    def elevated_spec_if_needed(self, spec: CommandSpec) -> CommandSpec:
        if not spec.requires_sudo:
            return spec
        if os.geteuid() == 0:
            return spec
        if not self.available():
            raise SudoUnavailableError("sudo is not installed; privileged operations are unavailable")
        return self.build_elevated_spec(spec)


def password_required_failure(stderr: str) -> bool:
    lowered = (stderr or "").lower()
    markers = (
        "incorrect password",
        "password is required",
        "no password was provided",
        "authentication failure",
        "sudo: a password is required",
    )
    return any(marker in lowered for marker in markers)


def clear_password(memory: list[str]) -> None:
    """Best-effort clearing of password copies held in local buffers."""

    for index in range(len(memory)):
        memory[index] = "\x00"
