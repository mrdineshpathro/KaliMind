"""Ollama backend implemented with the standard-library HTTP client."""

from __future__ import annotations

import json
import urllib.error
import urllib.request
from collections.abc import Iterator
from typing import Any, Callable, Dict, List, Optional

from kalimind.inference.base import (
    ApprovalRequired,
    BackendUnavailable,
    InferenceBackend,
    InferenceError,
    ModelInfo,
)


class OllamaBackend(InferenceBackend):
    """Local Ollama HTTP API (``/api/tags``, ``/api/generate``, ``/api/chat``)."""

    name = "ollama"

    def __init__(self, host: str = "http://127.0.0.1:11434", timeout: float = 120.0, context_size: int = 4096) -> None:
        self.host = (host or "http://127.0.0.1:11434").rstrip("/")
        self.timeout = float(timeout)
        self.context_size = max(512, int(context_size))

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------

    def _url(self, path: str) -> str:
        return f"{self.host}{path}"

    def _request(self, path: str, payload: Optional[Dict[str, Any]] = None, *, timeout: Optional[float] = None, stream: bool = False):
        url = self._url(path)
        data = None
        headers = {"Accept": "application/x-ndjson" if stream else "application/json"}
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers, method="POST" if payload is not None else "GET")
        try:
            return urllib.request.urlopen(request, timeout=timeout or self.timeout)
        except urllib.error.HTTPError as exc:
            body = ""
            try:
                body = exc.read().decode("utf-8", errors="replace")
            except Exception:
                pass
            raise InferenceError(f"Ollama returned HTTP {exc.code}: {body[:300]}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise BackendUnavailable(
                f"Ollama is not reachable at {self.host}. Start it with `ollama serve` or install it from https://ollama.com/download."
            ) from exc

    def is_available(self) -> bool:
        try:
            with self._request("/api/version", timeout=2.0) as response:
                response.read()
            return True
        except (InferenceError, OSError):
            return False

    def list_models(self) -> List[ModelInfo]:
        with self._request("/api/tags") as response:
            payload = json.loads(response.read().decode("utf-8"))
        models: List[ModelInfo] = []
        for entry in payload.get("models", []):
            details = entry.get("details") or {}
            models.append(
                ModelInfo(
                    name=entry.get("name") or entry.get("model") or "unknown",
                    backend=self.name,
                    family=details.get("family", ""),
                    quantization=details.get("quantization_level", ""),
                    size_bytes=entry.get("size"),
                    modified_at=entry.get("modified_at"),
                    description=details.get("description", ""),
                )
            )
        return models

    def model_info(self, model: str) -> Dict[str, Any]:
        with self._request("/api/show", {"model": model}) as response:
            payload = json.loads(response.read().decode("utf-8"))
        info = payload.get("model_info") or {}
        context_length = info.get("context_length")
        if context_length is None:
            for key in ("llama.context_length", "qwen2.context_length", "mistral.context_length"):
                if key in info:
                    context_length = info[key]
                    break
        details = payload.get("details") or {}
        return {
            "family": details.get("family", ""),
            "quantization": details.get("quantization_level", ""),
            "context_length": context_length,
            "parameter_size": details.get("parameter_size", ""),
            "license": payload.get("license", ""),
            "modified_at": payload.get("modified_at"),
        }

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
        options: Dict[str, Any] = {
            "temperature": float(temperature),
            "num_predict": int(max_tokens),
            "num_ctx": self.context_size,
            "stream": False,
        }
        payload: Dict[str, Any] = {"model": model, "prompt": prompt, "options": options}
        if system:
            payload["system"] = system
        with self._request("/api/generate", payload, timeout=timeout) as response:
            body = response.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
        except ValueError as exc:
            raise InferenceError("Ollama returned a non-JSON response") from exc
        if parsed.get("error"):
            raise InferenceError(str(parsed["error"]))
        text = parsed.get("response", "")
        if stream is not None and text:
            stream(text)
        return text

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
        options: Dict[str, Any] = {
            "temperature": float(temperature),
            "num_predict": int(max_tokens),
            "num_ctx": self.context_size,
            "stream": True,
        }
        payload: Dict[str, Any] = {"model": model, "prompt": prompt, "options": options}
        if system:
            payload["system"] = system
        with self._request("/api/generate", payload, timeout=timeout, stream=True) as response:
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except ValueError:
                    continue
                if chunk.get("error"):
                    raise InferenceError(str(chunk["error"]))
                text = chunk.get("response", "")
                if text:
                    yield text
                if chunk.get("done"):
                    return

    def health(self) -> bool:
        return self.is_available()

    def unload(self, model: str) -> bool:
        try:
            payload = {"model": model, "keep_alive": 0, "prompt": ""}
            with self._request("/api/generate", payload, timeout=10) as response:
                response.read()
            return True
        except (InferenceError, OSError):
            return False

    def pull(self, model: str, *, approve: Callable[[str], bool]) -> str:
        if not approve(f"Download model '{model}' from Ollama? This can consume disk space and network bandwidth."):
            raise ApprovalRequired("Model download was denied by the user")
        messages: List[str] = []
        with self._request("/api/pull", {"model": model, "stream": True}, stream=True) as response:
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line:
                    continue
                try:
                    chunk = json.loads(line)
                except ValueError:
                    continue
                status = chunk.get("status", "")
                if status:
                    messages.append(status)
                if chunk.get("error"):
                    raise InferenceError(str(chunk["error"]))
        return "; ".join(messages[-3:]) or f"Pull request completed for {model}"

    def chat(
        self,
        messages: List[Dict[str, str]],
        model: str,
        *,
        temperature: float = 0.2,
        max_tokens: int = 1200,
        stream: Optional[Callable[[str], None]] = None,
        timeout: Optional[float] = None,
    ) -> str:
        payload = {
            "model": model,
            "messages": messages,
            "stream": False,
            "options": {"temperature": temperature, "num_predict": max_tokens},
        }
        with self._request("/api/chat", payload, timeout=timeout) as response:
            parsed = json.loads(response.read().decode("utf-8"))
        if parsed.get("error"):
            raise InferenceError(str(parsed["error"]))
        text = (parsed.get("message") or {}).get("content", "")
        if stream is not None and text:
            stream(text)
        return text
