"""Banner rendering tests."""

from __future__ import annotations

from kalimind.banner import render_banner


def _info() -> dict[str, str]:
    return {
        "version": "0.3.0",
        "os": "Kali Linux 2025.1",
        "kernel": "6.12.0-kali",
        "username": "tester",
        "cpu": "Intel Core i7",
        "ram": "16 GiB",
        "gpu": "not detected",
        "model": "not selected",
        "mode": "interactive",
        "internet": "yes",
        "memory": "ok",
        "tools": "18 adapters",
    }


def test_banner_includes_version_and_os() -> None:
    rendered = render_banner(_info(), color=False)
    assert "KALIMIND" in rendered
    assert "Kali" in rendered
    assert "0.3.0" in rendered


def test_banner_handles_missing_model() -> None:
    info = _info()
    info["model"] = "not selected"
    rendered = render_banner(info, color=False)
    assert "not selected" in rendered
