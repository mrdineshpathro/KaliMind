"""Configuration loading, validation and persistence.

Configuration files may be YAML (preferred) or JSON. YAML support is optional
and degrades gracefully with a clear error message when PyYAML is unavailable.
"""

from __future__ import annotations

import copy
import json
import os
from collections.abc import Iterable, Mapping
from pathlib import Path
from typing import Any, Optional

from kalimind.config.defaults import (
    CONFIG_SCHEMA,
    DEFAULTS,
    FORBIDDEN_SETTINGS,
    SAFE_MODES,
)
from kalimind.utils.fs import atomic_write_text, read_text
from kalimind.utils.logging import get_logger

LOGGER = get_logger("config")


class ConfigError(ValueError):
    """Raised when configuration is invalid or unsafe."""


def _load_document(path: Path) -> dict[str, Any]:
    text = read_text(path)
    if not text.strip():
        return {}
    suffix = path.suffix.lower()
    if suffix in (".yaml", ".yml"):
        try:
            import yaml
        except ImportError as exc:  # pragma: no cover - depends on environment
            raise ConfigError(
                "YAML configuration requires PyYAML. Install it with "
                "`pip install kalimind-ai[config]` or use a .json config file."
            ) from exc
        data = yaml.safe_load(text)
    elif suffix == ".json":
        data = json.loads(text)
    elif suffix == ".toml":
        try:
            import tomllib
        except ImportError as exc:  # pragma: no cover - Python < 3.11
            raise ConfigError("TOML configuration requires Python 3.11 or newer.") from exc
        data = tomllib.loads(text)
    else:
        raise ConfigError(f"Unsupported configuration format: {suffix or '<none>'}")
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ConfigError("Configuration root must be a mapping.")
    return data


def _deep_merge(base: dict[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    result = copy.deepcopy(dict(base))
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = copy.deepcopy(value)
    return result


def _flatten_keys(mapping: Mapping[str, Any], prefix: str = "") -> Iterable[str]:
    for key, value in mapping.items():
        path = f"{prefix}.{key}" if prefix else str(key)
        if isinstance(value, Mapping):
            yield from _flatten_keys(value, path)
        else:
            yield path


def validate(config: Mapping[str, Any]) -> list[str]:
    """Return a list of validation problems; empty means valid."""

    problems: list[str] = []
    for key, expected in CONFIG_SCHEMA.items():
        section, _, name = key.partition(".")
        section_data = config.get(section)
        if not isinstance(section_data, Mapping) or name not in section_data:
            continue
        value = section_data[name]
        if not isinstance(value, expected):
            problems.append(f"{key} must be of type {expected}")
    for section, values in config.items():
        if not isinstance(values, Mapping) or section in {"app", "paths"}:
            continue
        for name in values:
            key = f"{section}.{name}"
            if key not in CONFIG_SCHEMA and key not in FORBIDDEN_SETTINGS:
                problems.append(f"{key} is not a recognised setting")
    for forbidden in FORBIDDEN_SETTINGS:
        section, _, name = forbidden.partition(".")
        section_data = config.get(section)
        if isinstance(section_data, Mapping) and name in section_data:
            problems.append(f"{forbidden} is forbidden: security safeguards cannot be disabled by configuration")
    mode = (config.get("execution") or {}).get("mode")
    if mode is not None and mode not in SAFE_MODES:
        problems.append(f"execution.mode '{mode}' is not a supported mode")
    temp = (config.get("inference") or {}).get("temperature")
    if isinstance(temp, (int, float)) and not 0.0 <= float(temp) <= 2.0:
        problems.append("inference.temperature must be between 0 and 2")
    context = (config.get("inference") or {}).get("context_size")
    if isinstance(context, int) and context < 512:
        problems.append("inference.context_size must be at least 512")
    max_tokens = (config.get("inference") or {}).get("max_tokens")
    if isinstance(max_tokens, int) and max_tokens < 1:
        problems.append("inference.max_tokens must be positive")
    steps = (config.get("execution") or {}).get("max_task_steps")
    if isinstance(steps, int) and not 1 <= steps <= 100:
        problems.append("execution.max_task_steps must be between 1 and 100")
    for directory in (config.get("execution") or {}).get("approved_directories") or []:
        if not isinstance(directory, str) or not directory.strip():
            problems.append("execution.approved_directories entries must be non-empty strings")
    return problems


def load_config(path: Optional[str | Path] = None) -> dict[str, Any]:
    """Load defaults, an optional user file and environment overrides."""

    config = copy.deepcopy(DEFAULTS)
    target = Path(path).expanduser() if path else None
    if target is None:
        try:
            from kalimind.utils.paths import config_file

            target = config_file()
        except Exception:  # pragma: no cover - defensive
            target = None
    if target is not None and target.exists():
        try:
            config = _deep_merge(config, _load_document(target))
        except (OSError, ValueError, ConfigError) as exc:
            raise ConfigError(f"Unable to read configuration {target}: {exc}") from exc
    _apply_environment(config)
    problems = validate(config)
    if problems:
        raise ConfigError("Invalid configuration: " + "; ".join(problems))
    return config


def _apply_environment(config: dict[str, Any]) -> None:
    mode = os.environ.get("KALIMIND_MODE")
    if mode:
        config.setdefault("execution", {})["mode"] = mode.lower()
    model = os.environ.get("KALIMIND_MODEL")
    if model:
        config.setdefault("inference", {})["model"] = model
    if os.environ.get("KALIMIND_NO_BANNER", "").lower() in {"1", "true", "yes"}:
        config.setdefault("ui", {})["show_banner"] = False
    if os.environ.get("KALIMIND_DRY_RUN", "").lower() in {"1", "true", "yes"}:
        config.setdefault("execution", {})["dry_run"] = True


def get(config: Mapping[str, Any], dotted_key: str, default: Any = None) -> Any:
    """Read a nested key such as ``inference.model``."""

    section, _, name = dotted_key.partition(".")
    section_data = config.get(section)
    if not isinstance(section_data, Mapping) or name not in section_data:
        return default
    return section_data[name]


def set_key(config: Mapping[str, Any], dotted_key: str, value: Any) -> dict[str, Any]:
    """Return a copy of *config* with one nested key replaced."""

    result = copy.deepcopy(dict(config))
    section, _, name = dotted_key.partition(".")
    if not section or not name:
        raise ConfigError(f"Invalid configuration key: {dotted_key}")
    section_data = result.setdefault(section, {})
    if not isinstance(section_data, dict):
        raise ConfigError(f"Configuration section '{section}' is not a mapping")
    section_data[name] = value
    return result


def save_config(config: Mapping[str, Any], path: Optional[str | Path] = None) -> Path:
    target = Path(path).expanduser() if path else None
    if target is None:
        from kalimind.utils.paths import config_file

        target = config_file()
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        import yaml

        content = yaml.safe_dump(dict(config), sort_keys=False, default_flow_style=False)
    except ImportError:
        target = target.with_suffix(".json")
        content = json.dumps(dict(config), indent=2, ensure_ascii=False)
    atomic_write_text(target, content)
    return target


def load_or_create(path: Optional[str | Path] = None) -> tuple[dict[str, Any], Optional[Path]]:
    """Load configuration, creating a documented default file when missing."""

    config = load_config(path)
    target = Path(path).expanduser() if path else None
    if target is None:
        try:
            from kalimind.utils.paths import config_file

            target = config_file()
        except Exception:  # pragma: no cover
            target = None
    if target is not None and not target.exists():
        try:
            save_config(config, target)
        except OSError:
            LOGGER.debug("Could not create default configuration file at %s", target)
    return config, target
