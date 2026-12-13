"""Default configuration for KaliMind AI.

Defaults are deliberately conservative: no telemetry, no external inference,
no unrestricted shell execution and no automatic privilege escalation.
"""

from __future__ import annotations

from typing import Any

from kalimind.utils.paths import config_file, database_file, logs_dir

DEFAULTS: dict[str, object] = {
    "app": {
        "name": "KaliMind AI",
        "version": "0.3.0",
        "startup_banner": True,
    },
    "inference": {
        "backend": "ollama",
        "model": None,
        "host": "http://127.0.0.1:11434",
        "temperature": 0.2,
        "max_tokens": 1200,
        "context_size": 4096,
        "request_timeout": 120.0,
        "auto_select": True,
        "cpu_threads": 4,
        "gpu_layers": -1,
        "keep_alive": "5m",
    },
    "execution": {
        "mode": "interactive",
        "command_timeout": 120.0,
        "max_task_steps": 12,
        "max_retries": 1,
        "dry_run": False,
        "output_limit": 65536,
        "approved_directories": [],
        "allow_network": False,
        "stream_output": True,
    },
    "security": {
        "require_approval_high": True,
        "require_approval_medium": True,
        "redact_secrets": True,
        "audit_log": True,
        "blocked_patterns": [],
        "sudo_session_timeout": 300,
    },
    "memory": {
        "enabled": True,
        "retrieval_limit": 5,
        "max_entries": 20000,
        "embedding_backend": "hashed",
        "auto_store_verified": True,
    },
    "logging": {
        "level": "INFO",
        "file": str(logs_dir() / "kalimind.log"),
        "rotate_mb": 5,
        "retention_days": 30,
    },
    "ui": {
        "theme": "kali-dark",
        "color_mode": "auto",
        "show_banner": True,
    },
    "privacy": {
        "telemetry": False,
        "external_inference": False,
        "upload_system_info": False,
    },
    "tools": {
        "adapters_enabled": True,
        "discovery_on_start": True,
    },
    "paths": {
        "config": str(config_file()),
        "database": str(database_file()),
    },
}

CONFIG_SCHEMA: dict[str, Any] = {
    "inference.backend": str,
    "inference.model": (str, type(None)),
    "inference.host": str,
    "inference.keep_alive": str,
    "inference.auto_select": bool,
    "inference.temperature": (int, float),
    "inference.max_tokens": int,
    "inference.context_size": int,
    "inference.request_timeout": (int, float),
    "inference.cpu_threads": int,
    "inference.gpu_layers": int,
    "execution.mode": str,
    "execution.command_timeout": (int, float),
    "execution.max_task_steps": int,
    "execution.max_retries": int,
    "execution.output_limit": int,
    "execution.dry_run": bool,
    "execution.allow_network": bool,
    "execution.stream_output": bool,
    "security.sudo_session_timeout": int,
    "execution.approved_directories": list,
    "security.require_approval_high": bool,
    "security.require_approval_medium": bool,
    "security.redact_secrets": bool,
    "security.audit_log": bool,
    "security.blocked_patterns": list,
    "memory.enabled": bool,
    "memory.retrieval_limit": int,
    "memory.max_entries": int,
    "memory.embedding_backend": str,
    "memory.auto_store_verified": bool,
    "logging.level": str,
    "logging.file": str,
    "logging.rotate_mb": int,
    "logging.retention_days": int,
    "ui.theme": str,
    "ui.color_mode": str,
    "ui.show_banner": bool,
    "privacy.telemetry": bool,
    "privacy.external_inference": bool,
    "privacy.upload_system_info": bool,
    "tools.adapters_enabled": bool,
    "tools.discovery_on_start": bool,
}

# Settings that must never be silently accepted, even if the user adds them.
FORBIDDEN_SETTINGS = (
    "execution.shell",
    "execution.allow_arbitrary_shell",
    "security.disable_policy",
    "security.allow_prompt_injection",
    "privacy.telemetry_enabled",
)

SAFE_MODES = (
    "chat",
    "suggest",
    "plan",
    "interactive",
    "auto",
    "offline",
    "safe",
    "debug",
)
