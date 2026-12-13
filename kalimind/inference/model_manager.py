"""Model discovery, selection, switching and local benchmarking."""

from __future__ import annotations

import json
import time
from collections.abc import Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from kalimind.config.loader import load_config, save_config
from kalimind.inference.base import (
    ApprovalRequired,
    InferenceBackend,
    InferenceError,
    ModelBenchmark,
    ModelInfo,
)
from kalimind.inference.hardware_optimizer import HardwareProfile, detect_hardware
from kalimind.inference.llama_cpp_backend import LlamaCppBackend
from kalimind.inference.ollama_backend import OllamaBackend
from kalimind.utils.fs import ensure_parent, read_text
from kalimind.utils.logging import get_logger
from kalimind.utils.paths import state_dir

LOGGER = get_logger("models")


class ModelManager:
    """Discovers local models and applies memory-aware selection heuristics."""

    def __init__(self, config: Optional[Mapping[str, Any]] = None, backends: Optional[Sequence[InferenceBackend]] = None) -> None:
        self.config = dict(config or {})
        inference = self.config.get("inference", {})
        self.backends: list[InferenceBackend] = list(backends) if backends else [
            OllamaBackend(
                host=inference.get("host", "http://127.0.0.1:11434"),
                timeout=inference.get("request_timeout", 120),
                context_size=inference.get("context_size", 4096),
            ),
            LlamaCppBackend(host=inference.get("llama_host", "http://127.0.0.1:8080"), model_path=inference.get("model_path")),
        ]
        self.preferred = inference.get("model")

    # ------------------------------------------------------------------
    # Discovery and selection
    # ------------------------------------------------------------------

    def available_backends(self) -> List[InferenceBackend]:
        return [backend for backend in self.backends if backend.is_available()]

    def discover(self) -> List[ModelInfo]:
        models: List[ModelInfo] = []
        for backend in self.backends:
            try:
                models.extend(backend.list_models())
            except Exception as exc:
                LOGGER.debug("Backend %s discovery failed: %s", backend.name, exc)
        return models

    def select_model(self, preferred: Optional[str] = None, profile: Optional[HardwareProfile] = None) -> Optional[ModelInfo]:
        models = self.discover()
        if not models:
            return None
        wanted = preferred or self.preferred
        if wanted:
            for model in models:
                if model.runnable is False:
                    continue
                if model.name == wanted or model.name.split(":")[0] == wanted.split(":")[0]:
                    return model
        if profile is None:
            try:
                profile = detect_hardware()
            except Exception:
                profile = HardwareProfile()
        max_bytes = _profile_size_budget(profile)
        runnable = [model for model in models if model.runnable]
        eligible = [
            model
            for model in runnable
            if model.size_bytes is not None and model.size_bytes <= max_bytes
        ]
        if not eligible:
            eligible = [model for model in runnable if model.size_bytes is None] or runnable or models
        return sorted(eligible, key=_selection_key)[0]

    def switch_model(self, model: str) -> bool:
        config = load_config()
        config = dict(config)
        config.setdefault("inference", {})["model"] = model
        try:
            save_config(config)
            self.preferred = model
            return True
        except Exception as exc:
            LOGGER.error("Could not persist model selection: %s", exc)
            return False

    def install_model(self, model: str, *, approve: Optional[Callable[[str], bool]] = None) -> str:
        if approve is None:
            def approve(_message: str) -> bool:
                return False
        for backend in self.backends:
            if not backend.is_available():
                continue
            try:
                if backend.name == "ollama" or backend.name.startswith("ollama"):
                    return backend.pull(model, approve=approve)
            except ApprovalRequired as exc:
                raise ApprovalRequired(str(exc)) from exc
            except Exception as exc:
                LOGGER.debug("Pull via %s failed: %s", backend.name, exc)
        raise ApprovalRequired("No available backend supports downloading this model.")

    def benchmark(self, model: str, *, prompt: Optional[str] = None) -> ModelBenchmark:
        prompt = prompt or "Reply with the single word: ready."
        started = time.monotonic()
        output = ""
        backend_name = "unknown"
        for backend in self.backends:
            if not backend.is_available():
                continue
            try:
                backend_name = backend.name
                output = backend.generate(prompt, model, max_tokens=16, timeout=60)
                elapsed = time.monotonic() - started
                output_tokens = max(1, len(output.split()))
                return ModelBenchmark(
                    model=model,
                    backend=backend_name,
                    elapsed_seconds=round(elapsed, 3),
                    prompt_tokens=max(1, len(prompt.split())),
                    output_tokens=output_tokens,
                    tokens_per_second=round(output_tokens / elapsed, 2) if elapsed > 0 else None,
                    measured_at=datetime.now(timezone.utc).isoformat(),
                )
            except Exception as exc:
                LOGGER.debug("Benchmark via %s failed: %s", backend.name, exc)
        raise InferenceError("No available backend could run the benchmark")

    def health_check(self) -> Dict[str, bool]:
        return {backend.name: backend.is_available() for backend in self.backends}

    def runtime(self) -> LocalModelRuntime:
        return LocalModelRuntime(self)


def _profile_size_budget(profile: HardwareProfile) -> int:
    if profile.profile == "low_spec":
        return int(3.0 * 1024 ** 3)
    if profile.profile == "performance":
        return int(13.0 * 1024 ** 3)
    return int(7.0 * 1024 ** 3)


def _selection_key(model: ModelInfo) -> tuple:
    family_priority = {
        "qwen2.5-coder": 0,
        "qwen2.5": 1,
        "llama3": 2,
        "llama": 3,
        "mistral": 4,
        "gemma": 5,
        "deepseek": 6,
        "phi": 7,
    }
    family = (model.family or model.name).lower()
    priority = min((value for key, value in family_priority.items() if key in family), default=20)
    size = model.size_bytes if model.size_bytes is not None else 10 ** 12
    return (priority, size)


class LocalModelRuntime:
    """Small adapter used by the agent for local explanations."""

    def __init__(self, manager: ModelManager) -> None:
        self.manager = manager
        self._selected: Optional[ModelInfo] = None

    def selected_model(self) -> Optional[str]:
        if self._selected is not None:
            return self._selected.name
        selected = self.manager.select_model()
        if selected is None:
            return None
        self._selected = selected
        return selected.name

    def backend(self):
        selected = self._selected
        if selected is None:
            selected = self.manager.select_model()
            self._selected = selected
        if selected is None:
            raise InferenceError("No local model is available")
        for backend in self.manager.backends:
            if backend.name == selected.backend:
                return backend, selected.name
        raise InferenceError(f"Backend for {selected.name} is unavailable")

    def generate(self, prompt: str, *, system: Optional[str] = None, stream: Optional[Callable[[str], None]] = None) -> str:
        backend, model = self.backend()
        return backend.generate(prompt, model, system=system, stream=stream)

    def generate_stream(self, prompt: str, *, system: Optional[str] = None):
        backend, model = self.backend()
        yield from backend.generate_stream(prompt, model, system=system)


def load_benchmark_history(path: Optional[Path] = None) -> List[Dict[str, Any]]:
    path = path or state_dir() / "benchmarks.json"
    text = read_text(path, max_bytes=2_000_000)
    if not text.strip():
        return []
    try:
        data = json.loads(text)
        return data if isinstance(data, list) else []
    except ValueError:
        return []


def save_benchmark(benchmark: ModelBenchmark, path: Optional[Path] = None) -> Path:
    target = path or state_dir() / "benchmarks.json"
    ensure_parent(target)
    history = load_benchmark_history(target)
    history.append(benchmark.to_dict())
    from kalimind.utils.fs import atomic_write_text

    atomic_write_text(target, json.dumps(history[-200:], indent=2, ensure_ascii=False) + "\n")
    return target
