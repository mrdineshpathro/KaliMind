"""Structured command validation tests."""

from __future__ import annotations

from pathlib import Path

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.security.validator import CommandValidator


def spec(*arguments: str, executable: str = "/bin/echo", working_directory: str | None = None) -> CommandSpec:
    return CommandSpec(
        executable=executable,
        arguments=arguments,
        risk=RiskLevel.LOW,
        working_directory=working_directory,
    )


def test_shell_metacharacters_are_rejected() -> None:
    result = CommandValidator().validate(spec("hello", ";", "rm -rf /"))
    assert result.valid is False
    assert any("shell metacharacter" in error for error in result.errors)


def test_control_characters_are_rejected() -> None:
    result = CommandValidator().validate(spec("hello\x00world"))
    assert result.valid is False
    assert any("control characters" in error for error in result.errors)


def test_missing_executable_is_rejected() -> None:
    result = CommandValidator().validate(spec("value", executable="/definitely/not/a/binary"))
    assert result.valid is False
    assert any("does not exist" in error for error in result.errors)


def test_approved_directory_is_accepted_and_outside_is_rejected(tmp_path: Path) -> None:
    validator = CommandValidator(approved_directories=[tmp_path])
    inside = validator.validate(spec("ok", executable="/bin/echo", working_directory=str(tmp_path)))
    assert inside.valid is True
    outside = validator.validate(spec("ok", executable="/bin/echo", working_directory=str(tmp_path.parent)))
    assert outside.valid is False
    assert any("outside the approved" in error for error in outside.errors)


def test_known_system_read_paths_are_allowed(tmp_path: Path) -> None:
    validator = CommandValidator(approved_directories=[tmp_path])
    result = validator.validate(spec("/etc/os-release", executable="/bin/cat"))
    assert result.valid is True


def test_parent_directory_reference_is_a_warning() -> None:
    result = CommandValidator().validate(spec("../notes.txt", executable="/bin/cat"))
    assert result.valid is True
    assert any("parent-directory" in warning for warning in result.warnings)
