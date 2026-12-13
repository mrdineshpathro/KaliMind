"""llama.cpp backend: local GGUF discovery plus optional llama-server API."""

from __future__ import annotations

import json
import shutil
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from kalimind.inference.base import (
    ApprovalRequired,
    BackendUnavailable,
    InferenceBackend,
    InferenceError,
    ModelInfo,
)


class LlamaCppBackend(InferenceBackend):
    """llama.cpp integration.

    Two modes are supported:

    1. ``llama-server`` running with its OpenAI-compatible HTTP API.
    2. Discovery of locally downloaded GGUF files. Without a server (or the
       optional ``llama-cpp-python`` bindings) GGUF files remain
       documentation-only; KaliMind never downloads arbitrary model files.
    """

    name = "llama.cpp"

    def __init__(self, host: str = "http://127.0.0.1:8080", model_path: Optional[str] = None, models_dir: Optional[str] = None) -> None:
        self.host = (host or "http://127.0.0.1:8080").rstrip("/")
        self.model_path = model_path
        self.models_dir = models_dir

    # ------------------------------------------------------------------
    # Discovery
    # ------------------------------------------------------------------

    def _gguf_files(self) -> List[Path]:
        roots: List[Path] = []
        if self.models_dir:
            roots.append(Path(self.models_dir).expanduser())
        roots.extend(
            [
                Path.home() / ".cache" / "kalimind" / "models",
                Path.home() / ".local" / "share" / "kalimind" / "models",
            ]
        )
        files: List[Path] = []
        for root in roots:
            if not root.exists():
                continue
            try:
                files.extend(sorted(root.rglob("*.gguf")))
            except OSError:
                continue
        return files

    def list_models(self) -> List[ModelInfo]:
        models: List[ModelInfo] = []
        for path in self._gguf_files():
            try:
                size = path.stat().st_size
            except OSError:
                size = None
            models.append(
                ModelInfo(
                    name=path.stem,
                    backend=self.name,
                    local=True,
                    path=str(path),
                    size_bytes=size,
                    description="Local GGUF file (documentation-only until a server or reviewed load is configured)",
                    runnable=False,
                )
            )
        server_models = self._server_models()
        models.extend(server_models)
        return models

    def _server_models(self) -> List[ModelInfo]:
        try:
            with self._get("/v1/models", timeout=2.0) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except Exception:
            return []
        models: List[ModelInfo] = []
        for entry in payload.get("data", []):
            name = entry.get("id", "unknown")
            models.append(ModelInfo(name=name, backend=self.name, local=True, description="Served by llama-server"))
        return models

    # ------------------------------------------------------------------
    # HTTP helpers
    # ------------------------------------------------------------------

    def _url(self, path: str) -> str:
        return f"{self.host}{path}"

    def _get(self, path: str, timeout: float):
        request = urllib.request.Request(self._url(path), method="GET")
        try:
            return urllib.request.urlopen(request, timeout=timeout)
        except urllib.error.HTTPError as exc:
            raise InferenceError(f"llama-server returned HTTP {exc.code}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise BackendUnavailable(
                f"llama-server is not reachable at {self.host}. Start it with `llama-server -m model.gguf`."
            ) from exc

    def is_available(self) -> bool:
        if shutil.which("llama-server") is None and not self._gguf_files():
            return False
        try:
            with self._get("/health", timeout=2.0) as response:
                response.read()
            return True
        except Exception:
            return bool(self._gguf_files())

    # ------------------------------------------------------------------
    # Generation
    # ------------------------------------------------------------------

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
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": model,
            "messages": messages,
            "temperature": float(temperature),
            "max_tokens": int(max_tokens),
            "stream": False,
        }
        with self._post("/v1/chat/completions", payload, timeout=timeout) as response:
            parsed = json.loads(response.read().decode("utf-8"))
        choices = parsed.get("choices") or []
        text = ""
        if choices:
            message = choices[0].get("message") or {}
            text = message.get("content", "") or choices[0].get("text", "")
        if parsed.get("error"):
            raise InferenceError(str(parsed["error"]))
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
        messages = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        payload = {
            "model": model,
            "messages": messages,
            "temperature": float(temperature),
            "max_tokens": int(max_tokens),
            "stream": True,
        }
        with self._post("/v1/chat/completions", payload, timeout=timeout, stream=True) as response:
            for raw_line in response:
                line = raw_line.decode("utf-8", errors="replace").strip()
                if not line or line == "data: [DONE]":
                    if line == "data: [DONE]":
                        return
                    continue
                if line.startswith("data:"):
                    line = line[len("data:") :].strip()
                try:
                    chunk = json.loads(line)
                except ValueError:
                    continue
                if chunk.get("error"):
                    raise InferenceError(str(chunk["error"]))
                for choice in chunk.get("choices", []):
                    text = (choice.get("delta") or {}).get("content", "") or choice.get("text", "")
                    if text:
                        yield text

    def _post(self, path: str, payload: Dict[str, Any], *, timeout: Optional[float] = None, stream: bool = False):
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            self._url(path),
            data=data,
            headers={"Content-Type": "application/json", "Accept": "text/event-stream" if stream else "application/json"},
            method="POST",
        )
        try:
            return urllib.request.urlopen(request, timeout=timeout or 120.0)
        except urllib.error.HTTPError as exc:
            raise InferenceError(f"llama-server returned HTTP {exc.code}") from exc
        except (urllib.error.URLError, OSError) as exc:
            raise BackendUnavailable(f"llama-server is not reachable at {self.host}") from exc

    def model_info(self, model: str) -> Dict[str, Any]:
        info: Dict[str, Any] = {"path": self.model_path} if self.model_path else {}
        if self.model_path:
            path = Path(self.model_path)
            if path.exists():
                info["size_bytes"] = path.stat().st_size
                info["context_length"] = None
        return info

    def health(self) -> bool:
        return self.is_available()

    def unload(self, model: str) -> bool:
        # llama-server unloads by exiting; no remote unload endpoint is assumed.
        return False

    def pull(self, model: str, *, approve: Callable[[str], bool]) -> str:
        raise ApprovalRequired(
            "llama.cpp downloads are not automated. Place a reviewed GGUF file in the models directory and configure llama-server."
        )
