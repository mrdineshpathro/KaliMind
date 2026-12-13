"""Planner tests."""

from __future__ import annotations

import pytest

from kalimind.core.intent import parse_intent
from kalimind.core.models import Plan
from kalimind.core.planner import Planner
from kalimind.security.policy import RiskLevel
from kalimind.tools.bootstrap import build_default_registry


@pytest.fixture
def planner() -> Planner:
    return Planner(build_default_registry())


def test_hardware_plan_has_indexed_steps(planner: Planner) -> None:
    intent = parse_intent("check my NVIDIA GPU").intent
    plan = planner.plan(intent)
    assert isinstance(plan, Plan)
    assert plan.intent.category == "hardware"
    assert plan.steps
    assert [step.index for step in plan.steps] == list(range(len(plan.steps)))
    assert plan.steps[0].command is not None


def test_commandless_steps_are_optional(planner: Planner) -> None:
    plan = planner.plan(parse_intent("check my NVIDIA GPU").intent)
    explanations = [step for step in plan.steps if step.command is None]
    assert explanations
    assert all(step.optional is True for step in explanations)


def test_install_plan_marks_mutation_optional(planner: Planner) -> None:
    plan = planner.plan(parse_intent("install nmap").intent)
    mutation_steps = [
        step for step in plan.steps if step.command and step.command.risk.rank >= RiskLevel.MEDIUM.rank
    ]
    assert mutation_steps
    assert all(step.optional is False for step in mutation_steps)
    assert any(step.command and step.command.requires_sudo for step in mutation_steps)


def test_network_plan_contains_read_only_probes(planner: Planner) -> None:
    plan = planner.plan(parse_intent("why is my internet not working").intent)
    assert plan.intent.category == "network"
    commands = [step.command.command_line for step in plan.steps if step.command]
    assert any("resolv.conf" in line for line in commands)
    assert all(step.risk.rank <= RiskLevel.MEDIUM.rank for step in plan.steps)
