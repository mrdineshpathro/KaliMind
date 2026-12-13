"""JSON helpers with tolerant decoding for untrusted local data."""

from __future__ import annotations

import json
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from kalimind.utils.fs import atomic_write_text, read_text


def read_json(path: Path, default: Any = None) -> Any:
    try:
        text = read_text(Path(path), max_bytes=5_000_000)
        if not text.strip():
            return default
        return json.loads(text)
    except (OSError, ValueError, TypeError):
        return default


def write_json(path: Path, payload: Any, indent: int = 2) -> Path:
    return atomic_write_text(Path(path), json.dumps(payload, indent=indent, ensure_ascii=False, default=str) + "\n")


def read_jsonl(path: Path, max_lines: int = 5000) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    text = read_text(Path(path), max_bytes=20_000_000)
    for line in text.splitlines()[:max_lines]:
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except ValueError:
            continue
        if isinstance(item, dict):
            entries.append(item)
    return entries


def write_jsonl(path: Path, entries: Iterable[dict[str, Any]]) -> Path:
    ensure = getattr(path, "parent", None)
    if ensure is not None:
        ensure.mkdir(parents=True, exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        for entry in entries:
            handle.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    return path
