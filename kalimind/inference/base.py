"""Backend abstraction for local language-model inference."""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any, Callable, Dict, Optional


class InferenceError(RuntimeError):
    """Base error for inference failures."""


class BackendUnavailable(InferenceError):
    """Raised when a backend is not installed or not reachable."""


class ModelNotFoundError(InferenceError):
    pass


class ApprovalRequired(InferenceError):
    """Raised when a model download or load needs explicit user approval."""


@dataclass
class ModelInfo:
    name: str
    backend: str
    local: bool = True
    family: str = ""
    quantization: str = ""
    size_bytes: Optional[int] = None
    context_length: Optional[int] = None
    modified_at: Optional[str] = None
    path: Optional[str] = None
    description: str = ""
    runnable: bool = True

    @property
    def size_gb(self) -> Optional[float]:
        if self.size_bytes is None:
            return None
        return round(self.size_bytes / (1024 ** 3), 2)

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "backend": self.backend,
            "local": self.local,
            "family": self.family,
            "quantization": self.quantization,
            "size_bytes": self.size_bytes,
            "size_gb": self.size_gb,
            "context_length": self.context_length,
            "modified_at": self.modified_at,
            "path": self.path,
            "description": self.description,
            "runnable": self.runnable,
        }


@dataclass
class ModelBenchmark:
    model: str
    backend: str
    elapsed_seconds: float
    prompt_tokens: int
    output_tokens: int
    tokens_per_second: Optional[float]
    measured_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "model": self.model,
            "backend": self.backend,
            "elapsed_seconds": self.elapsed_seconds,
            "prompt_tokens": self.prompt_tokens,
            "output_tokens": self.output_tokens,
            "tokens_per_second": self.tokens_per_second,
            "measured_at": self.measured_at,
        }


class InferenceBackend(ABC):
    """A local inference backend. Implementations never upload data."""

    name = "base"

    @abstractmethod
    def is_available(self) -> bool:
        """Return True when the backend is installed and reachable."""

    @abstractmethod
    def list_models(self) -> list[ModelInfo]:
        """List locally available models."""

    @abstractmethod
    def generate(
        self,
        prompt: str,
        model: str,
        *,
        system: Optional[str] = None,
        temperature: float = 0.2,
        max_tokens: int = 1200,
        stream: Optional[Callable[[str], None]] = None,
        timeout: Optional[float] = None,
    ) -> str:
        """Generate a complete response and return it as a string."""

    def generate_stream(
        self,
        prompt: str,
        model: str,
        *,
        system: Optional[str] = None,
        temperature: float = 0.2,
        max_tokens: int = 1200,
        timeout: Optional[float] = None,
    ) -> Iterator[str]:
        """Yield response chunks; the default collects ``generate`` output."""
        yield self.generate(
            prompt,
            model,
            system=system,
            temperature=temperature,
            max_tokens=max_tokens,
            timeout=timeout,
        )

    def model_info(self, model: str) -> Dict[str, Any]:
        return {}

    def health(self) -> bool:
        try:
            return bool(self.list_models())
        except Exception:
            return False

    def unload(self, model: str) -> bool:
        return False

    def pull(self, model: str, *, approve: Callable[[str], bool]) -> str:
        raise ApprovalRequired("This backend does not support downloading models")


@dataclass
class ModelHandle:
    info: ModelInfo
    backend: InferenceBackend
