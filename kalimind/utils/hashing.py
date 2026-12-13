"""Stable hashing helpers (never use Python's salted ``hash``)."""

from __future__ import annotations

import hashlib
import json
from typing import Any


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def stable_hash(payload: Any) -> str:
    """Deterministic SHA-256 of a JSON-serialisable payload."""

    try:
        encoded = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        encoded = repr(payload)
    return sha256_text(encoded)


def short_hash(text: str, length: int = 12) -> str:
    return sha256_text(text)[:length]
