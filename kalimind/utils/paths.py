"""XDG-compliant filesystem locations for KaliMind AI.

User data never lives inside the repository. All paths honour the XDG Base
Directory specification and can be overridden for tests or for portable
installations.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from pathlib import Path

APP = "kalimind"


def _env_path(env_var: str, fallback: Path) -> Path:
    value = os.environ.get(env_var)
    if value:
        return Path(value).expanduser()
    return fallback


def config_dir() -> Path:
    return _env_path("XDG_CONFIG_HOME", Path.home() / ".config") / APP


def data_dir() -> Path:
    return _env_path("XDG_DATA_HOME", Path.home() / ".local" / "share") / APP


def state_dir() -> Path:
    return _env_path("XDG_STATE_HOME", Path.home() / ".local" / "state") / APP


def cache_dir() -> Path:
    return _env_path("XDG_CACHE_HOME", Path.home() / ".cache") / APP


def logs_dir() -> Path:
    return state_dir() / "logs"


def plugins_dir() -> Path:
    return data_dir() / "plugins"


def models_dir() -> Path:
    return data_dir() / "models"


def config_file() -> Path:
    override = os.environ.get("KALIMIND_CONFIG")
    if override:
        return Path(override).expanduser()
    return config_dir() / "config.yaml"


def database_file() -> Path:
    return state_dir() / "kalimind.db"


def audit_file() -> Path:
    return logs_dir() / "audit.jsonl"


def application_log_file() -> Path:
    return logs_dir() / "kalimind.log"


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def ensure_runtime_dirs() -> dict[str, Path]:
    """Create every runtime directory and return the resolved locations."""

    dirs = {
        "config": ensure_dir(config_dir()),
        "data": ensure_dir(data_dir()),
        "state": ensure_dir(state_dir()),
        "cache": ensure_dir(cache_dir()),
        "logs": ensure_dir(logs_dir()),
        "plugins": ensure_dir(plugins_dir()),
        "models": ensure_dir(models_dir()),
    }
    return dirs


def ensure_data_dirs() -> dict[str, Path]:
    dirs = {
        "data": ensure_dir(data_dir()),
        "state": ensure_dir(state_dir()),
        "cache": ensure_dir(cache_dir()),
        "plugins": ensure_dir(plugins_dir()),
        "models": ensure_dir(models_dir()),
    }
    return dirs


def as_path_list(values: Iterable[str | Path] | None) -> list[str]:
    """Normalise an iterable of paths to absolute, expanded strings."""

    result: list[str] = []
    for value in values or []:
        if value is None:
            continue
        text = str(value).strip()
        if not text:
            continue
        result.append(str(Path(text).expanduser().resolve()))
    return result
