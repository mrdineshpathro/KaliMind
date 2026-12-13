"""Permission-boundary tests."""

from __future__ import annotations

import pytest

from kalimind.security import permissions


def test_require_non_root_rejects_root(monkeypatch) -> None:
    monkeypatch.setattr(permissions.os, "geteuid", lambda: 0, raising=False)
    with pytest.raises(RuntimeError, match="must not run as root"):
        permissions.require_non_root()


def test_require_non_root_allows_normal_user(monkeypatch) -> None:
    monkeypatch.setattr(permissions.os, "geteuid", lambda: 1000, raising=False)
    permissions.require_non_root()
