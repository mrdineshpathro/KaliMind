"""Configuration loading and validation tests."""

from __future__ import annotations

from pathlib import Path

import pytest

from kalimind.config.loader import ConfigError, load_config, save_config, set_key, validate


def test_defaults_are_safe(isolated_env) -> None:
    config = load_config()
    assert config["privacy"]["telemetry"] is False
    assert config["privacy"]["external_inference"] is False
    assert config["execution"]["mode"] == "interactive"


def test_invalid_setting_type_is_reported(isolated_env) -> None:
    config = load_config()
    config["execution"]["command_timeout"] = "not-a-number"
    problems = validate(config)
    assert problems
    assert any("command_timeout" in problem for problem in problems)


def test_yaml_round_trip(isolated_env) -> None:
    config = load_config()
    config["inference"]["model"] = "llama3:8b"
    target = save_config(config)
    assert target.exists()
    reloaded = load_config()
    assert reloaded["inference"]["model"] == "llama3:8b"


def test_unknown_setting_is_rejected(isolated_env) -> None:
    config = load_config()
    config["execution"]["invented_switch"] = True
    assert validate(config)


def test_set_key_persists(isolated_env) -> None:
    updated = set_key(load_config(), "inference.model", "qwen3:8b")
    save_config(updated)
    assert load_config()["inference"]["model"] == "qwen3:8b"


def test_unsupported_format_is_rejected(isolated_env, tmp_path: Path) -> None:
    path = tmp_path / "config.txt"
    path.write_text("hello", encoding="utf-8")
    with pytest.raises(ConfigError):
        load_config(path)
