"""Inference-model selection tests (no network access required)."""

from __future__ import annotations

from dataclasses import dataclass

from kalimind.inference.base import ModelInfo
from kalimind.inference.hardware_optimizer import HardwareProfile
from kalimind.inference.model_manager import ModelManager


@dataclass
class FakeBackend:
    name: str
    models: list[ModelInfo]

    def list_models(self):
        return list(self.models)


def test_runnable_flag_defaults_to_true() -> None:
    model = ModelInfo(name="demo", backend="ollama")
    assert model.runnable is True
    assert model.to_dict()["runnable"] is True


def test_manager_skips_non_runnable_gguf_models() -> None:
    manager = ModelManager(
        backends=[
            FakeBackend(
                "ollama",
                [
                    ModelInfo(name="small", backend="ollama", size_bytes=1_000_000_000, context_length=4096),
                    ModelInfo(name="gguf", backend="llama.cpp", size_bytes=1_000_000_000, runnable=False),
                ],
            )
        ]
    )
    selected = manager.select_model(profile=HardwareProfile())
    assert selected is not None
    assert selected.name == "small"


def test_manager_prefers_explicit_runnable_model() -> None:
    manager = ModelManager(
        backends=[
            FakeBackend(
                "ollama",
                [
                    ModelInfo(name="small", backend="ollama", size_bytes=1_000_000_000),
                    ModelInfo(name="gguf", backend="llama.cpp", size_bytes=2_000_000_000, runnable=False),
                ],
            )
        ]
    )
    selected = manager.select_model("gguf", profile=HardwareProfile())
    assert selected is not None
    assert selected.runnable is True


def test_llama_cpp_gguf_discovery_is_documentation_only(tmp_path) -> None:
    from kalimind.inference.llama_cpp_backend import LlamaCppBackend

    gguf = tmp_path / "model.gguf"
    gguf.write_bytes(b"GGUF")
    backend = LlamaCppBackend(models_dir=str(tmp_path))
    models = backend.list_models()
    assert models
    assert all(model.runnable is False for model in models)
    assert models[0].size_bytes == 4
