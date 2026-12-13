"""Secret-redaction tests."""

from __future__ import annotations

from kalimind.security.redaction import looks_like_secret, redact_text, sanitize_for_memory


def test_known_tokens_are_redacted() -> None:
    text = "token ghp_" + "a" * 24 + " leaked"
    assert "[REDACTED]" in redact_text(text)
    assert "ghp_" not in redact_text(text)


def test_assignments_are_redacted_but_key_is_preserved() -> None:
    redacted = redact_text("password=hunter2")
    assert redacted == "password=[REDACTED]"


def test_private_key_blocks_are_redacted() -> None:
    block = "-----BEGIN RSA PRIVATE KEY-----\nsecret\n-----END RSA PRIVATE KEY-----"
    assert "private key" in redact_text(block)
    assert "secret" not in redact_text(block)


def test_contains_secret_detects_assignments() -> None:
    assert looks_like_secret("API_KEY=abc123") is True
    assert looks_like_secret("nothing sensitive here") is False


def test_sanitize_for_memory_strips_control_characters() -> None:
    cleaned = sanitize_for_memory("line\x01with control")
    assert "\x01" not in cleaned
