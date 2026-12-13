"""Deterministic local embeddings with optional NumPy acceleration."""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Iterable, Sequence
from typing import Any, List

try:  # NumPy is optional; the pure-Python path is always available.
    import numpy as _np
except Exception:  # pragma: no cover - depends on environment
    _np = None


_TOKEN_RE = re.compile(r"[a-z0-9_]{2,}")


class HashedEmbedder:
    """Stable bag-of-words embedding using hashed feature indices.

    The embedding is deterministic across processes (no salted hashes) and is
    used only for local similarity search; it is never sent anywhere.
    """

    def __init__(self, dimensions: int = 128) -> None:
        self.dimensions = max(16, int(dimensions))

    def embed(self, text: str) -> List[float]:
        vector = [0.0] * self.dimensions
        for token in _TOKEN_RE.findall(text.lower()):
            digest = hashlib.sha256(token.encode("utf-8")).digest()
            index = int.from_bytes(digest[:4], "big") % self.dimensions
            sign = 1.0 if digest[4] % 2 == 0 else -1.0
            vector[index] += sign
        norm = math.sqrt(sum(value * value for value in vector))
        if norm > 0:
            vector = [value / norm for value in vector]
        return vector

    def embed_many(self, texts: Iterable[str]) -> List[List[float]]:
        return [self.embed(text) for text in texts]


def cosine_similarity(left: Sequence[float], right: Sequence[float]) -> float:
    if _np is not None:
        a = _np.asarray(left, dtype=float)
        b = _np.asarray(right, dtype=float)
        denominator = float(_np.linalg.norm(a) * _np.linalg.norm(b))
        if denominator == 0.0:
            return 0.0
        return float(_np.dot(a, b) / denominator)
    dot = sum(a * b for a, b in zip(left, right))
    left_norm = math.sqrt(sum(a * a for a in left))
    right_norm = math.sqrt(sum(b * b for b in right))
    if left_norm == 0.0 or right_norm == 0.0:
        return 0.0
    return dot / (left_norm * right_norm)


def get_embedder(name: str = "hashed", dimensions: int = 128) -> HashedEmbedder:
    if name in {"hashed", "local", "default", ""}:
        return HashedEmbedder(dimensions=dimensions)
    raise ValueError(f"Unsupported embedding backend: {name}")


def semantic_rank(query: str, records: Sequence[Any], embedder: HashedEmbedder, limit: int) -> List[Any]:
    """Return records ranked by cosine similarity to the query embedding."""

    if not records:
        return []
    query_vector = embedder.embed(query)
    scored = []
    for record in records:
        text = f"{record.title} {record.content}"
        score = cosine_similarity(query_vector, embedder.embed(text))
        scored.append((score, record))
    scored.sort(key=lambda item: (-item[0], getattr(item[1], "updated_at", "")))
    return [record for _, record in scored[:limit]]
