"""Shared fixtures for the KaliMind test suite.

The test suite runs on ordinary development machines, so every test that
needs a Kali host mocks ``/etc/os-release`` through the documented
``KALIMIND_OS_RELEASE_PATH`` override. No test touches the real system release
file, the real sudo configuration or the network.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture
def isolated_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Point every XDG directory and the config file at a temporary tree."""

    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "data"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.setenv("XDG_CACHE_HOME", str(tmp_path / "cache"))
    monkeypatch.setenv("KALIMIND_CONFIG", str(tmp_path / "config" / "config.yaml"))
    return tmp_path


@pytest.fixture
def kali_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A synthetic Kali release file used by the OS-support tests."""

    path = tmp_path / "os-release-kali"
    path.write_text(
        'ID=kali\n'
        'ID_LIKE="debian"\n'
        'PRETTY_NAME="Kali Linux 2025.1"\n'
        'VERSION_ID="2025.1"\n'
        'VERSION="2025.1"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("KALIMIND_OS_RELEASE_PATH", str(path))
    return path


@pytest.fixture
def debian_release(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """A synthetic Debian release file used to prove unsupported-host refusal."""

    path = tmp_path / "os-release-debian"
    path.write_text(
        'PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\n'
        'ID=debian\n'
        'VERSION_ID="12"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("KALIMIND_OS_RELEASE_PATH", str(path))
    return path
