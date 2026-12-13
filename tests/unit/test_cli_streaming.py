"""CLI streaming tests for local model explanations."""

from __future__ import annotations

import argparse

from kalimind.cli import cmd_ask
from kalimind.core.agent import AgentResponse


class FakeAgent:
    def __init__(self, chunks: list[str]) -> None:
        self.chunks = chunks
        self.calls: list[dict[str, object]] = []

    def respond(self, prompt: str, **kwargs: object) -> AgentResponse:
        self.calls.append(kwargs)
        stream_callback = kwargs.get("stream_callback")
        if callable(stream_callback):
            for chunk in self.chunks:
                stream_callback(chunk)
        return AgentResponse(
            kind="answer",
            text="".join(self.chunks) + "\n\nPlan:\n1. inspect",
            model_text="".join(self.chunks),
            deterministic_text="Plan:\n1. inspect",
            streamed=callable(stream_callback),
        )


class FakeRuntime:
    def __init__(self, chunks: list[str]) -> None:
        self.console = None
        self.agent = FakeAgent(chunks)
        self.config = {"inference": {"model": "fake:1b"}, "execution": {"mode": "interactive"}}
        self.system_info = {}
        self.memory = None
        self.approval = None


def test_ask_stream_prints_each_token_once_then_the_plan(monkeypatch, capsys) -> None:
    import kalimind.cli as cli

    monkeypatch.setattr(cli, "_console_for", lambda config, args: object())
    runtime = FakeRuntime(["Local ", "explanation."])

    code = cmd_ask(argparse.Namespace(question="why is my disk full?", mode="chat", stream=True), runtime)

    output = capsys.readouterr().out
    assert code == 0
    assert output == "Local explanation.\nPlan:\n1. inspect\n"
    assert runtime.agent.calls[0]["stream_callback"] is not None


def test_ask_without_stream_buffers_the_explanation(monkeypatch, capsys) -> None:
    import kalimind.cli as cli

    monkeypatch.setattr(cli, "_console_for", lambda config, args: object())
    runtime = FakeRuntime(["Local ", "explanation."])

    code = cmd_ask(argparse.Namespace(question="why is my disk full?", mode="chat"), runtime)

    output = capsys.readouterr().out
    assert code == 0
    assert output == "Local explanation.\n\nPlan:\n1. inspect\n"
    assert runtime.agent.calls[0]["stream_callback"] is None


def test_ask_json_mode_never_streams(monkeypatch, capsys) -> None:
    import kalimind.cli as cli

    monkeypatch.setattr(cli, "_console_for", lambda config, args: object())
    runtime = FakeRuntime(["Local ", "explanation."])

    code = cmd_ask(argparse.Namespace(question="why is my disk full?", mode="chat", json=True, stream=True), runtime)

    payload = capsys.readouterr().out.strip()
    assert code == 0
    assert payload.startswith("{")
    assert "stream_callback" not in runtime.agent.calls[0]
