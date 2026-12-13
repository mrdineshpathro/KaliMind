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


class FakeRuntime:
    def __init__(self, chunks: list[str], *, fail: bool = False) -> None:
        self.chunks = chunks
        self.fail = fail

    def selected_model(self) -> str:
        return "fake:1b"

    def generate(self, prompt: str, *, system: str | None = None) -> str:
        return "buffered explanation"

    def generate_stream(self, prompt: str, *, system: str | None = None):
        yield from self.chunks
        if self.fail:
            raise RuntimeError("stream failed")


def test_streaming_explanation_is_yielded_incrementally() -> None:
    chunks: list[str] = []
    runtime = FakeRuntime(["Local explanation. ", "No commands were run."])
    agent = Agent({"privacy": {"external_inference": False}}, runtime=runtime)

    response = agent.respond("check my GPU", mode="chat", stream_callback=chunks.append)

    assert chunks == ["Local explanation. ", "No commands were run."]
    assert response.streamed is True
    assert response.model_text == "Local explanation. No commands were run."
    assert "Request: check my GPU" in response.text


def test_buffered_explanation_uses_generate_without_a_stream_callback() -> None:
    runtime = FakeRuntime([])
    agent = Agent({"privacy": {"external_inference": False}}, runtime=runtime)

    response = agent.respond("check my GPU", mode="chat")

    assert response.model_text == "buffered explanation"
    assert response.streamed is False


def test_streaming_failure_keeps_partial_output_and_falls_back_to_the_plan() -> None:
    chunks: list[str] = []
    runtime = FakeRuntime(["partial answer"], fail=True)
    agent = Agent({"privacy": {"external_inference": False}}, runtime=runtime)

    response = agent.respond("check my GPU", mode="chat", stream_callback=chunks.append)

    assert chunks == ["partial answer"]
    assert response.streamed is True
    assert response.model_text == "partial answer"
    assert "Request: check my GPU" in response.text
