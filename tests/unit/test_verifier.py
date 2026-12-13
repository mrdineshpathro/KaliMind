"""Postcondition verification tests."""

from __future__ import annotations

import sys

from kalimind.core.executor import CommandExecutor
from kalimind.core.models import PlanStep, VerificationProbe
from kalimind.core.verifier import VerificationAgent
from kalimind.security.policy import CommandSpec


def _step(probe: VerificationProbe | None = None) -> PlanStep:
    return PlanStep(
        index=0,
        title="Run a probe",
        description="test",
        command=CommandSpec(executable=sys.executable, arguments=("-c", "print('ok')")),
        verification=probe,
    )


def test_failed_step_is_not_verified() -> None:
    agent = VerificationAgent(CommandExecutor())
    result = agent.verify(
        _step(),
        type("Result", (), {"ok": False, "metadata": {}})(),
    )
    assert result.passed is False
    assert result.verified is False


def test_dry_run_skips_the_probe() -> None:
    agent = VerificationAgent(CommandExecutor())
    result = agent.verify(_step(), type("Result", (), {"ok": True, "metadata": {"dry_run": True}})())
    assert result.passed is True
    assert result.verified is False


def test_successful_probe_is_verified() -> None:
    agent = VerificationAgent(CommandExecutor())
    probe = VerificationProbe(
        tool="python3",
        action="evaluate",
        command=CommandSpec(executable=sys.executable, arguments=("-c", "print('ready')")),
        expect_output_contains=("ready",),
    )
    result = agent.verify(_step(probe), type("Result", (), {"ok": True, "metadata": {}})())
    assert result.passed is True
    assert result.verified is True


def test_failed_probe_fails_the_step() -> None:
    agent = VerificationAgent(CommandExecutor())
    probe = VerificationProbe(
        tool="python3",
        action="evaluate",
        command=CommandSpec(executable=sys.executable, arguments=("-c", "print('missing')")),
        expect_output_contains=("ready",),
    )
    result = agent.verify(_step(probe), type("Result", (), {"ok": True, "metadata": {}})())
    assert result.passed is False
    assert result.verified is True
