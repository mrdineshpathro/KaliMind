"""Textual TUI smoke tests (skipped when Textual is unavailable)."""

from __future__ import annotations

import pytest

pytest.importorskip("textual")

from kalimind.ui.tui import KaliMindTUI


class FakeRuntime:
    def __init__(self) -> None:
        self.config = {"execution": {"mode": "interactive"}}

    def agent(self):
        return None


def test_tui_builds_app() -> None:
    app = KaliMindTUI(FakeRuntime()).build_app()
    assert app is not None
    assert hasattr(app, "run")
