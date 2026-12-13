"""Secret redaction for logs, memory and user-facing output.

Redaction is intentionally conservative: it targets high-confidence secret
shapes and key/value assignments rather than guessing at arbitrary strings.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from typing import Any

REDACTED = "[REDACTED]"

# High-confidence token formats.
_TOKEN_PATTERNS: tuple[str, ...] = (
    r"sk-[A-Za-z0-9_\-]{16,}",
    r"ghp_[A-Za-z0-9]{20,}",
    r"github_pat_[A-Za-z0-9_]{20,}",
    r"xox[baprs]-[A-Za-z0-9\-]{10,}",
    r"AKIA[0-9A-Z]{16}",
    r"eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}",
)

# Key/value assignments for credentials.
_ASSIGNMENT_PATTERNS: tuple[str, ...] = (
    r"(?i)\b(password|passwd|pwd)\s*[:=]\s*[^\s,;]{1,}",
    r"(?i)\b(secret|client[_-]?secret|api[_-]?key|access[_-]?key|auth[_-]?token|token)\s*[:=]\s*[^\s,;]{1,}",
    r"(?i)\b(authorization)\s*:\s*bearer\s+[^\s,;]+",
    r"(?i)\b(session|sessionid|cookie)\s*[:=]\s*[^\s;]{4,}",
)

_PRIVATE_KEY_PATTERN = r"-----BEGIN [A-Z ]*PRIVATE KEY-----[\s\S]*?-----END [A-Z ]*PRIVATE KEY-----"

_COMPILED_TOKEN = tuple(re.compile(pattern) for pattern in _TOKEN_PATTERNS)
_COMPILED_ASSIGNMENT = tuple(re.compile(pattern) for pattern in _ASSIGNMENT_PATTERNS)
_COMPILED_PRIVATE_KEY = re.compile(_PRIVATE_KEY_PATTERN)


class Redactor:
    """Stateful helper that applies consistent redaction rules."""

    def __init__(self, enabled: bool = True, extra_patterns: Sequence[str] = ()) -> None:
        self.enabled = enabled
        self.extra = tuple(re.compile(pattern, re.IGNORECASE) for pattern in extra_patterns)

    def redact(self, text: str) -> str:
        if not self.enabled or not text:
            return text
        result = _COMPILED_PRIVATE_KEY.sub(f"{REDACTED} (private key)", text)
        for pattern in self.extra:
            result = pattern.sub(REDACTED, result)
        for pattern in _COMPILED_ASSIGNMENT:
            result = pattern.sub(lambda match: f"{match.group(1).split('=')[0].split(':')[0].strip()}={REDACTED}", result)
        for pattern in _COMPILED_TOKEN:
            result = pattern.sub(REDACTED, result)
        return result

    def redact_value(self, value: Any) -> Any:
        if isinstance(value, str):
            return self.redact(value)
        if isinstance(value, Mapping):
            return {str(key): self.redact_value(item) for key, item in value.items()}
        if isinstance(value, list):
            return [self.redact_value(item) for item in value]
        if isinstance(value, tuple):
            return tuple(self.redact_value(item) for item in value)
        return value

    def contains_secret(self, text: str) -> bool:
        if not text:
            return False
        if _COMPILED_PRIVATE_KEY.search(text):
            return True
        for pattern in _COMPILED_TOKEN:
            if pattern.search(text):
                return True
        return any(pattern.search(text) for pattern in _COMPILED_ASSIGNMENT)


def redact_text(text: str, extra_patterns: Sequence[str] = ()) -> str:
    return Redactor(enabled=True, extra_patterns=extra_patterns).redact(text)


def redact_mapping(payload: Mapping[str, Any], extra_patterns: Sequence[str] = ()) -> dict[str, Any]:
    return Redactor(enabled=True, extra_patterns=extra_patterns).redact_value(dict(payload))


def looks_like_secret(text: str) -> bool:
    return Redactor(enabled=True).contains_secret(text)


def sanitize_for_memory(text: str, limit: int = 2000) -> str:
    """Strip secrets and control characters before persisting anything."""

    from kalimind.utils.text import safe_summary

    cleaned = safe_summary(text, limit)
    return redact_text(cleaned)
