"""Sudo-broker safety tests."""

from __future__ import annotations

import pytest

from kalimind.security.policy import CommandSpec
from kalimind.security.sudo_broker import SudoBroker, SudoUnavailableError, clear_password


def test_broker_rejects_empty_password() -> None:
    broker = SudoBroker(password_provider=lambda: "")
    with pytest.raises(SudoUnavailableError):
        broker.request_password()


def test_broker_does_not_store_password() -> None:
    broker = SudoBroker(password_provider=lambda: "secret")
    assert broker.request_password() == "secret"
    assert not hasattr(broker, "_password")
    assert not hasattr(broker, "password")


def test_broker_without_sudo_is_unavailable(monkeypatch) -> None:
    monkeypatch.setattr("kalimind.security.sudo_broker.shutil.which", lambda _name: None)
    broker = SudoBroker()
    assert broker.available() is False
    assert broker.has_cached_credentials() is False


def test_elevated_spec_uses_noninteractive_sudo_when_credentials_exist() -> None:
    broker = SudoBroker(password_provider=lambda: "secret")
    broker.sudo_path = "/usr/bin/sudo"
    broker.has_cached_credentials = lambda timeout=5.0: True  # type: ignore[method-assign]
    spec = CommandSpec(executable="/bin/true", arguments=())
    elevated = broker.build_elevated_spec(spec)
    assert elevated.requires_sudo is True
    assert elevated.executable == "/usr/bin/sudo"
    assert elevated.arguments == ("-n", "--", "/bin/true")


def test_clear_password_overwrites_buffer() -> None:
    buffer = ["secret", "secret"]
    clear_password(buffer)
    assert buffer == ["\x00", "\x00"]
