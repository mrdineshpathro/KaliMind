"""Text utilities shared across modules."""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable

_WHITESPACE_RE = re.compile(r"[ \t\r\f\v]+")
_MULTILINE_RE = re.compile(r"\n{3,}")


def truncate(text: str, limit: int, marker: str = "\n… [truncated]") -> str:
    if limit <= 0 or len(text) <= limit:
        return text
    if len(marker) >= limit:
        return text[:limit]
    return text[: limit - len(marker)] + marker


def normalize_ws(text: str) -> str:
    return _WHITESPACE_RE.sub(" ", text).strip()


def collapse_blank_lines(text: str) -> str:
    return _MULTILINE_RE.sub("\n\n", text).strip()


def slugify(text: str) -> str:
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", ascii_text).strip("-").lower()
    return cleaned or "item"


def tokenize(text: str) -> list[str]:
    """Language-agnostic tokenisation used for lexical retrieval."""

    return [token for token in re.findall(r"[A-Za-z0-9_./-]{2,}", text.lower())]


def looks_like_path(text: str) -> bool:
    return bool(re.match(r"^(/|~|\./|\.\./|[A-Za-z]:[\\/])", text.strip()))


def display_command(spec: object) -> str:
    """Render a command spec for humans without ever invoking a shell."""

    from kalimind.security.policy import CommandSpec

    if not isinstance(spec, CommandSpec):
        return str(spec)
    import shlex

    return shlex.join([spec.executable, *spec.arguments])


def safe_summary(text: str, limit: int = 1200) -> str:
    cleaned = "".join(
        character if character.isprintable() or character in "\n\t" else " " for character in text
    )
    return collapse_blank_lines(cleaned)[:limit]


def first_line(text: str, limit: int = 160) -> str:
    for line in text.splitlines():
        stripped = line.strip()
        if stripped:
            return truncate(stripped, limit)
    return ""


def summarize_output(text: str, limit: int = 500) -> str:
    """Produce a compact, single-paragraph summary of command output."""

    cleaned = collapse_blank_lines(text)
    return truncate(cleaned, limit)


def redact_inline(text: str, patterns: Iterable[str] = ()) -> str:
    from kalimind.security.redaction import redact_text

    return redact_text(text, extra_patterns=list(patterns))
