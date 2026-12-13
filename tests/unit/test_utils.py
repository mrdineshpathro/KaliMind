"""Text and filesystem utility tests."""

from __future__ import annotations

from pathlib import Path

from kalimind.utils.fs import atomic_write_text, read_text
from kalimind.utils.text import slugify, summarize_output, tokenize


def test_slugify_is_stable_and_safe() -> None:
    assert slugify("My First Task!") == "my-first-task"
    assert slugify("///") == "item"


def test_tokenize_keeps_paths_and_identifiers() -> None:
    tokens = tokenize("check /etc/resolv.conf and GPU_utilization")
    assert "/etc/resolv.conf" in tokens
    assert "gpu_utilization" in tokens


def test_summarize_output_collapses_noise() -> None:
    summary = summarize_output("one\n\n\n\ntwo\n\n", limit=100)
    assert summary == "one\n\ntwo"


def test_atomic_write_replaces_content(tmp_path: Path) -> None:
    target = tmp_path / "file.txt"
    atomic_write_text(target, "first")
    atomic_write_text(target, "second")
    assert read_text(target) == "second"
    assert not list(tmp_path.glob("*.tmp"))
