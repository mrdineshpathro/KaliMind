"""Agent facade tests."""

from __future__ import annotations

import pytest

from kalimind.core.agent import Agent
from kalimind.tools.bootstrap import build_default_registry


def test_plan_mode_explains_without_report() -> None:
    agent = Agent({"execution": {"mode": "plan"}}, registry=build_default_registry())
    response = agent.respond("check my NVIDIA GPU", mode="plan")
    assert response.kind == "plan"
    assert response.report is None
    assert response.plan is not None
    assert response.plan.steps


def test_root_guard_is_enforced_by_agent(monkeypatch) -> None:
    agent = Agent({"execution": {"mode": "chat"}}, registry=build_default_registry())
    monkeypatch.setattr("kalimind.core.agent.require_non_root", lambda: (_ for _ in ()).throw(RuntimeError("root")))
    with pytest.raises(RuntimeError, match="root"):
        agent.respond("status", mode="chat")
