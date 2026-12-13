"""Small, defensive filesystem helpers."""

from __future__ import annotations

import os
import tempfile
from collections.abc import Iterable
from pathlib import Path

from kalimind.utils.text import truncate


def ensure_parent(path: Path) -> Path:
    parent = path.parent
    if str(parent):
        parent.mkdir(parents=True, exist_ok=True)
    return path


def atomic_write_text(path: Path, content: str, encoding: str = "utf-8") -> Path:
    """Write *content* atomically so a crash cannot truncate user data."""

    ensure_parent(path)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding=encoding, newline="\n") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise
    return path


def read_text(path: Path, max_bytes: int = 1_000_000) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return truncate(handle.read(max_bytes + 1), max_bytes)
    except (OSError, UnicodeError):
        return ""


def write_text(path: Path, content: str) -> Path:
    return atomic_write_text(path, content)


def is_within(path: Path, root: Path) -> bool:
    """Return True when *path* is *root* or a descendant of *root*."""

    try:
        resolved = path.expanduser().resolve()
        resolved_root = root.expanduser().resolve()
        resolved.relative_to(resolved_root)
        return True
    except (ValueError, OSError):
        return False


def iter_files(path: Path, pattern: str = "*", max_depth: int = 3) -> Iterable[Path]:
    """Yield files under *path* up to *max_depth*, ignoring unreadable entries."""

    root = Path(path)
    if not root.exists():
        return
    try:
        entries = sorted(root.iterdir(), key=lambda item: str(item))
    except OSError:
        return
    for entry in entries:
        try:
            if entry.is_dir() and not entry.is_symlink():
                if max_depth > 1:
                    yield from iter_files(entry, pattern, max_depth - 1)
            elif entry.is_file():
                if entry.match(pattern):
                    yield entry
        except OSError:
            continue
