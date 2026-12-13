"""Interactive model-selection tests for the CLI."""

from __future__ import annotations

from argparse import Namespace
from types import SimpleNamespace

from kalimind.cli import build_parser, cmd_models
from kalimind.inference.base import ModelInfo
from kalimind.ui.console import Console


class FakeModelManager:
    def __init__(self, models: list[ModelInfo]) -> None:
        self.models = models
        self.selected: str | None = None

    def discover(self) -> list[ModelInfo]:
        return list(self.models)

    def switch_model(self, model: str) -> bool:
        self.selected = model
        return True


def _runtime(models: list[ModelInfo]) -> tuple[SimpleNamespace, FakeModelManager]:
    manager = FakeModelManager(models)
    runtime = SimpleNamespace(
        models=manager,
        config={"inference": {"model": None}},
        console=Console(color_mode="never"),
    )
    return runtime, manager


def test_parser_allows_models_select_without_a_model() -> None:
    args = build_parser().parse_args(["models", "select"])
    assert args.models_command == "select"
    assert args.model is None


def test_select_without_argument_prompts_and_persists_the_choice(monkeypatch, capsys) -> None:
    models = [
        ModelInfo(
            name="alpha:8b",
            backend="ollama",
            size_bytes=4_000_000_000,
            quantization="Q4_K_M",
        ),
        ModelInfo(name="beta:3b", backend="ollama", size_bytes=2_000_000_000),
    ]
    runtime, manager = _runtime(models)
    monkeypatch.setattr("builtins.input", lambda _prompt="": "2")

    assert cmd_models(Namespace(models_command="select"), runtime) == 0
    assert manager.selected == "beta:3b"

    output = capsys.readouterr().out
    assert "1. alpha:8b" in output
    assert "2. beta:3b" in output
    assert "Selected 'beta:3b'" in output


def test_select_without_argument_reprompts_after_invalid_input(monkeypatch, capsys) -> None:
    models = [
        ModelInfo(name="alpha:8b", backend="ollama"),
        ModelInfo(name="beta:3b", backend="ollama"),
    ]
    runtime, manager = _runtime(models)
    answers = iter(["not-a-number", "2"])
    monkeypatch.setattr("builtins.input", lambda _prompt="": next(answers))

    assert cmd_models(Namespace(models_command="select"), runtime) == 0
    assert manager.selected == "beta:3b"
    assert "Please enter a number" in capsys.readouterr().out


def test_select_without_argument_aborts_when_input_is_unavailable(monkeypatch, capsys) -> None:
    runtime, manager = _runtime([ModelInfo(name="alpha:8b", backend="ollama")])

    def raise_eof(_prompt: str = "") -> str:
        raise EOFError

    monkeypatch.setattr("builtins.input", raise_eof)

    assert cmd_models(Namespace(models_command="select"), runtime) == 1
    assert manager.selected is None
    assert "No model selected" in capsys.readouterr().out


def test_select_without_argument_rejects_documentation_only_models(capsys) -> None:
    runtime, manager = _runtime(
        [ModelInfo(name="local.gguf", backend="llama.cpp", runnable=False)]
    )

    assert cmd_models(Namespace(models_command="select"), runtime) == 1
    assert manager.selected is None
    assert "No runnable local models" in capsys.readouterr().out


def test_select_with_explicit_model_skips_the_picker(monkeypatch) -> None:
    runtime, manager = _runtime([ModelInfo(name="alpha:8b", backend="ollama")])

    def unexpected_prompt(_prompt: str = "") -> str:
        raise AssertionError("the picker must not be shown for an explicit model")

    monkeypatch.setattr("builtins.input", unexpected_prompt)

    assert cmd_models(Namespace(models_command="select", model="alpha:8b"), runtime) == 0
    assert manager.selected == "alpha:8b"


def test_select_with_explicit_model_requires_a_discovered_model(capsys) -> None:
    runtime, manager = _runtime([])

    assert cmd_models(Namespace(models_command="select", model="alpha:8b"), runtime) == 1
    assert manager.selected is None
    assert "No local models discovered" in capsys.readouterr().out
