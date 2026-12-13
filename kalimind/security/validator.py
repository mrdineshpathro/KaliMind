"""Structured command validation and path-safety checks."""

from __future__ import annotations

import os
import shlex
import shutil
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from kalimind.security.policy import CommandSpec

# Characters that would only be meaningful to a shell. Execution never uses a
# shell, so rejecting them removes an entire class of injection attacks.
SHELL_METACHARACTERS = frozenset(";|&<>$`")
CONTROL_CHARACTERS = "".join(chr(index) for index in range(0, 32) if index not in {9, 10, 13})

# Commands whose arguments are commonly file paths.
SYSTEM_READ_PATHS = frozenset(
    {
        "/etc/resolv.conf",
        "/etc/hosts",
        "/etc/os-release",
        "/etc/hostname",
        "/etc/machine-id",
        "/proc/loadavg",
        "/proc/meminfo",
        "/proc/uptime",
    }
)

PATH_COMMANDS = frozenset(
    {
        "cat",
        "cd",
        "cp",
        "rm",
        "mv",
        "mkdir",
        "rmdir",
        "touch",
        "chmod",
        "chown",
        "ln",
        "ls",
        "find",
        "grep",
        "head",
        "tail",
        "less",
        "stat",
        "file",
        "tar",
        "unzip",
        "zip",
        "sha256sum",
        "md5sum",
        "diff",
        "cmp",
        "tee",
        "install",
        "truncate",
        "sed",
        "awk",
        "git",
    }
)


@dataclass
class ValidationResult:
    valid: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    resolved_executable: Optional[str] = None
    resolved_working_directory: Optional[str] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "errors": list(self.errors),
            "warnings": list(self.warnings),
            "resolved_executable": self.resolved_executable,
            "resolved_working_directory": self.resolved_working_directory,
        }


class CommandValidator:
    def __init__(
        self,
        approved_directories: Optional[Sequence[str | Path]] = None,
        allowed_characters: bool = True,
    ) -> None:
        self.approved_directories = [Path(item).expanduser().resolve() for item in (approved_directories or [])]
        self.allowed_characters = allowed_characters

    def validate(self, spec: CommandSpec, *, check_executable: bool = True, check_directory: bool = True) -> ValidationResult:
        errors: list[str] = []
        warnings: list[str] = []
        resolved_executable = spec.executable
        resolved_directory = spec.working_directory

        if not spec.executable or not spec.executable.strip():
            errors.append("Executable is empty")
        else:
            if any(character in spec.executable for character in CONTROL_CHARACTERS):
                errors.append("Executable contains control characters")
            candidate = Path(spec.executable).expanduser()
            if check_executable:
                if not candidate.is_absolute():
                    looked_up = shutil.which(spec.executable)
                    if not looked_up:
                        errors.append(f"Executable not found on PATH: {spec.executable}")
                    else:
                        candidate = Path(looked_up)
                        resolved_executable = str(candidate)
                if not candidate.exists():
                    errors.append(f"Executable does not exist: {candidate}")
                elif not candidate.is_file():
                    errors.append(f"Executable is not a regular file: {candidate}")
                elif not os.access(str(candidate), os.X_OK):
                    errors.append(f"Executable is not executable: {candidate}")
                if candidate.is_symlink():
                    warnings.append(f"Executable path is a symlink: {candidate}")

        for index, argument in enumerate(spec.arguments):
            if not isinstance(argument, str):
                errors.append(f"Argument {index} is not a string")
                continue
            if any(character in argument for character in CONTROL_CHARACTERS):
                errors.append(f"Argument {index} contains control characters")
            if any(character in argument for character in SHELL_METACHARACTERS):
                errors.append(f"Argument {index} contains a shell metacharacter: {argument!r}")
            if "\x00" in argument:
                errors.append(f"Argument {index} contains a NUL byte")

        if check_directory and spec.working_directory:
            directory = Path(spec.working_directory).expanduser()
            if not directory.is_absolute():
                errors.append("Working directory must be an absolute path")
            elif not directory.exists():
                errors.append(f"Working directory does not exist: {directory}")
            elif not directory.is_dir():
                errors.append(f"Working directory is not a directory: {directory}")
            else:
                resolved_directory = str(directory.resolve())
                if self.approved_directories:
                    resolved = directory.resolve()
                    if not any(resolved == root or resolved.is_relative_to(root) for root in self.approved_directories):
                        errors.append("Working directory is outside the approved directories")
                if directory.is_symlink():
                    warnings.append(f"Working directory is a symlink: {directory}")

        executable_name = Path(spec.executable).name if spec.executable else ""
        if executable_name in PATH_COMMANDS:
            for index, argument in enumerate(spec.arguments):
                if argument in {"-", "--"} or argument.startswith("-"):
                    continue
                if ".." in Path(argument).parts:
                    warnings.append(f"Argument {index} contains a parent-directory reference: {argument!r}")
                if argument.startswith(("/", "~")):
                    if argument in SYSTEM_READ_PATHS:
                        continue
                    candidate = Path(argument).expanduser()
                    try:
                        resolved = candidate.resolve()
                    except OSError:
                        continue
                    if self.approved_directories:
                        if not any(resolved == root or resolved.is_relative_to(root) for root in self.approved_directories):
                            errors.append(
                                f"Path argument {index} resolves outside the approved directories: {resolved}"
                            )

        valid = not errors
        return ValidationResult(
            valid=valid,
            errors=errors,
            warnings=warnings,
            resolved_executable=resolved_executable,
            resolved_working_directory=resolved_directory,
        )

    def describe(self, spec: CommandSpec) -> str:
        return shlex.join([spec.executable, *spec.arguments])

    def protected_target(self, spec: CommandSpec) -> Optional[str]:
        """Return the resolved protected system path targeted by *spec*, if any."""

        from kalimind.security.policy import _protected_target

        return _protected_target(spec.arguments)
