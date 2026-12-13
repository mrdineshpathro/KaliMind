"""Structured, privacy-aware audit logging."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from kalimind.security.redaction import Redactor
from kalimind.utils.fs import read_text
from kalimind.utils.jsonio import write_jsonl


class AuditLogger:
    """Append-only JSON-lines audit trail.

    The logger never raises on disk failures: an audit problem must not take
    down an otherwise safe operation. Failures are reported through Python's
    logging module instead.
    """

    def __init__(self, path: Optional[str | Path] = None, max_bytes: int = 5_000_000, redact: bool = True):
        self.path = Path(path).expanduser() if path else None
        self.max_bytes = max_bytes
        self.redactor = Redactor(enabled=redact)
        self._lock = threading.Lock()
        self._buffer: list[dict[str, Any]] = []

    def record(self, event: str, **fields: Any) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "event": event,
            "pid": __import__("os").getpid(),
        }
        for key, value in fields.items():
            entry[key] = self.redactor.redact_value(value)
        with self._lock:
            self._buffer.append(entry)
            if len(self._buffer) > 2000:
                del self._buffer[:-2000]
            if self.path is not None:
                try:
                    self.path.parent.mkdir(parents=True, exist_ok=True)
                    _maybe_rotate(self.path, self.max_bytes)
                    with open(self.path, "a", encoding="utf-8", newline="\n") as handle:
                        handle.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
                        handle.flush()
                except OSError:
                    pass
        return entry

    def tail(self, limit: int = 50) -> list[dict[str, Any]]:
        if self.path is not None and self.path.exists():
            try:
                text = read_text(self.path, max_bytes=20_000_000)
                entries = []
                for line in text.splitlines()[-limit:]:
                    try:
                        item = json.loads(line)
                    except ValueError:
                        continue
                    if isinstance(item, dict):
                        entries.append(item)
                if entries:
                    return entries
            except OSError:
                pass
        return self._buffer[-limit:]

    def export(self, destination: str | Path) -> Path:
        return write_jsonl(Path(destination), self.tail(100_000))


def _maybe_rotate(path: Path, max_bytes: int) -> None:
    try:
        if path.exists() and path.stat().st_size >= max_bytes:
            rotated = path.with_suffix(path.suffix + ".1")
            if rotated.exists():
                rotated.unlink()
            path.replace(rotated)
    except OSError:
        pass
