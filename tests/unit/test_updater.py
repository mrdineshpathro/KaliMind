"""Release-check and update-command tests."""

from __future__ import annotations

import json
import sys
import urllib.error
from argparse import Namespace
from types import SimpleNamespace

from kalimind.cli import cmd_update
from kalimind.system.updater import (
    UpdateInfo,
    fetch_latest_release,
    install_release,
    is_newer,
    parse_version,
)
from kalimind.ui.console import Console


class FakeResponse:
    def __init__(self, payload: dict) -> None:
        self.payload = payload

    def __enter__(self) -> FakeResponse:
        return self

    def __exit__(self, *_args: object) -> bool:
        return False

    def read(self) -> bytes:
        return json.dumps(self.payload).encode("utf-8")


def _runtime() -> SimpleNamespace:
    return SimpleNamespace(console=Console(color_mode="never"))


def test_version_comparison_handles_tags_and_suffixes() -> None:
    assert parse_version("v0.1.0") == (0, 1, 0)
    assert parse_version("0.2.0-rc1") == (0, 2, 0)
    assert is_newer("v0.2.0", "0.1.0") is True
    assert is_newer("0.1.1", "0.1.0") is True
    assert is_newer("0.1.0", "0.1.0") is False


def test_fetch_latest_release_parses_the_release_feed() -> None:
    payload = {
        "tag_name": "v0.3.0",
        "html_url": "https://github.com/mrdineshpathro/KaliMind/releases/tag/v0.3.0",
        "published_at": "2026-12-20T10:00:00Z",
        "body": "Added the update command.",
    }
    info = fetch_latest_release(opener=lambda *_args, **_kwargs: FakeResponse(payload))
    assert info.latest_version == "0.3.0"
    assert info.release_tag == "v0.3.0"
    assert info.available is True
    assert info.release_url.endswith("/v0.3.0")
    assert info.published_at == "2026-12-20T10:00:00Z"
    assert info.notes == "Added the update command."


def test_fetch_latest_release_reports_network_failures() -> None:
    def unavailable(*_args: object, **_kwargs: object) -> object:
        raise urllib.error.URLError("offline")

    info = fetch_latest_release(opener=unavailable)
    assert info.available is False
    assert "offline" in info.error


def test_install_release_uses_the_tagged_source_archive() -> None:
    calls: list[list[str]] = []

    def runner(command: list[str]) -> SimpleNamespace:
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    ok, message = install_release("0.2.0", runner=runner)
    assert ok is True
    assert "v0.2.0" in message
    assert calls
    assert calls[0][:4] == [sys.executable, "-m", "pip", "install"]
    assert "--no-deps" in calls[0]
    assert calls[0][-1].endswith("/refs/tags/v0.2.0.tar.gz")


def test_install_release_preserves_the_original_tag() -> None:
    calls: list[list[str]] = []

    def runner(command: list[str]) -> SimpleNamespace:
        calls.append(command)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    ok, _message = install_release("0.2.0", tag="release-0.2.0", runner=runner)
    assert ok is True
    assert calls[0][-1].endswith("/refs/tags/release-0.2.0.tar.gz")


def test_install_release_surfaces_pip_failures() -> None:
    def runner(_command: list[str]) -> SimpleNamespace:
        return SimpleNamespace(returncode=1, stdout="", stderr="network unavailable")

    ok, message = install_release("0.2.0", runner=runner)
    assert ok is False
    assert "network unavailable" in message


def test_update_reports_when_already_current(monkeypatch, capsys) -> None:
    monkeypatch.setattr("kalimind.cli.check_for_update", lambda: UpdateInfo(current_version="0.1.0"))
    assert cmd_update(Namespace(check=False, yes=False, json_output=False), _runtime()) == 0
    assert "up to date" in capsys.readouterr().out


def test_update_asks_before_installing(monkeypatch, capsys) -> None:
    info = UpdateInfo(current_version="0.1.0", latest_version="0.2.0", available=True, notes="New features")
    monkeypatch.setattr("kalimind.cli.check_for_update", lambda: info)
    monkeypatch.setattr("builtins.input", lambda *_args, **_kwargs: "y")
    monkeypatch.setattr(
        "kalimind.cli.install_release",
        lambda version, tag=None: (True, f"Installed KaliMind AI v{version}."),
    )

    assert cmd_update(Namespace(check=False, yes=False, json_output=False), _runtime()) == 0
    output = capsys.readouterr().out
    assert "v0.2.0 is available" in output
    assert "New features" in output
    assert "Installed KaliMind AI v0.2.0." in output


def test_update_can_be_declined(monkeypatch, capsys) -> None:
    info = UpdateInfo(current_version="0.1.0", latest_version="0.2.0", available=True)
    monkeypatch.setattr("kalimind.cli.check_for_update", lambda: info)
    monkeypatch.setattr("builtins.input", lambda *_args, **_kwargs: "n")

    assert cmd_update(Namespace(check=False, yes=False, json_output=False), _runtime()) == 0
    assert "cancelled" in capsys.readouterr().out


def test_update_check_mode_does_not_prompt(monkeypatch, capsys) -> None:
    info = UpdateInfo(current_version="0.1.0", latest_version="0.2.0", available=True)

    def unexpected_prompt(*_args: object, **_kwargs: object) -> str:
        raise AssertionError("check mode must not prompt")

    monkeypatch.setattr("kalimind.cli.check_for_update", lambda: info)
    monkeypatch.setattr("builtins.input", unexpected_prompt)

    assert cmd_update(Namespace(check=True, yes=False, json_output=False), _runtime()) == 0
    assert "Release notes" in capsys.readouterr().out


def test_update_json_does_not_install_without_yes(monkeypatch, capsys) -> None:
    info = UpdateInfo(current_version="0.1.0", latest_version="0.2.0", available=True)
    monkeypatch.setattr("kalimind.cli.check_for_update", lambda: info)

    assert cmd_update(Namespace(check=False, yes=False, json_output=True), _runtime()) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["update_available"] is True
    assert payload["updated"] is False
    assert "--yes" in payload["message"]


def test_update_json_installs_with_yes(monkeypatch, capsys) -> None:
    info = UpdateInfo(current_version="0.1.0", latest_version="0.2.0", available=True, release_tag="v0.2.0")
    monkeypatch.setattr("kalimind.cli.check_for_update", lambda: info)
    monkeypatch.setattr(
        "kalimind.cli.install_release",
        lambda version, tag=None: (True, f"Installed KaliMind AI v{version}."),
    )

    assert cmd_update(Namespace(check=False, yes=True, json_output=True), _runtime()) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["updated"] is True
    assert payload["release_tag"] == "v0.2.0"


def test_update_reports_network_failures(monkeypatch, capsys) -> None:
    info = UpdateInfo(current_version="0.1.0", error="Could not check for updates: offline")
    monkeypatch.setattr("kalimind.cli.check_for_update", lambda: info)

    assert cmd_update(Namespace(check=False, yes=False, json_output=False), _runtime()) == 1
    assert "offline" in capsys.readouterr().out


def test_update_reports_install_failures(monkeypatch, capsys) -> None:
    info = UpdateInfo(current_version="0.1.0", latest_version="0.2.0", available=True)
    monkeypatch.setattr("kalimind.cli.check_for_update", lambda: info)
    monkeypatch.setattr("kalimind.cli.install_release", lambda _version, tag=None: (False, "pip failed"))

    assert cmd_update(Namespace(check=False, yes=True, json_output=False), _runtime()) == 1
    assert "pip failed" in capsys.readouterr().out
