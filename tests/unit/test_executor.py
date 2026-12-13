"""Structured execution tests."""

from __future__ import annotations

import sys
import threading

import pytest

from kalimind.core.executor import CommandExecutionError, CommandExecutor, PermissionDeniedError
from kalimind.security.policy import CommandSpec, RiskLevel


def make_executor(tmp_path) -> CommandExecutor:
    return CommandExecutor(config={"execution": {"approved_directories": [str(tmp_path)]}})


def test_dry_run_never_spawns_a_process(tmp_path) -> None:
    result = make_executor(tmp_path).execute(
        CommandSpec(executable="/definitely/not/a/binary", arguments=("x",)),
        dry_run=True,
    )
    assert result.ok is True
    assert result.metadata["dry_run"] is True
    assert "Would execute" in result.stdout


def test_successful_command_captures_stdout(tmp_path) -> None:
    result = make_executor(tmp_path).execute(
        CommandSpec(executable=sys.executable, arguments=("-c", "print('hello')")),
        approval_granted=True,
    )
    assert result.ok is True
    assert "hello" in result.stdout


def test_failing_command_reports_exit_code(tmp_path) -> None:
    result = make_executor(tmp_path).execute(
        CommandSpec(executable=sys.executable, arguments=("-c", "import sys\nsys.exit(3)")),
        approval_granted=True,
    )
    assert result.ok is False
    assert result.exit_code == 3


def test_shell_metacharacter_is_rejected(tmp_path) -> None:
    with pytest.raises(CommandExecutionError):
        make_executor(tmp_path).execute(
            CommandSpec(executable="/bin/echo", arguments=("hello", ";", "id")),
            approval_granted=True,
        )


def test_sudo_command_requires_privilege(tmp_path) -> None:
    with pytest.raises(PermissionDeniedError):
        make_executor(tmp_path).execute(
            CommandSpec(executable="/bin/echo", arguments=("hi",), requires_sudo=True),
            approval_granted=True,
        )


def test_pre_cancelled_event_stops_execution(tmp_path) -> None:
    event = threading.Event()
    event.set()
    result = make_executor(tmp_path).execute(
        CommandSpec(executable="/bin/echo", arguments=("hi",)),
        approval_granted=True,
        cancel_event=event,
    )
    assert result.cancelled is True


def test_timeout_marks_result(tmp_path) -> None:
    result = make_executor(tmp_path).execute(
        CommandSpec(
            executable=sys.executable,
            arguments=("-c", "import time\ntime.sleep(5)"),
            timeout=0.3,
        ),
        approval_granted=True,
    )
    assert result.timed_out is True


def test_blocked_command_is_never_spawned(tmp_path) -> None:
    with pytest.raises(PermissionDeniedError):
        make_executor(tmp_path).execute(
            CommandSpec(executable="/bin/rm", arguments=("-rf", "/"), risk=RiskLevel.HIGH),
            approval_granted=True,
        )
