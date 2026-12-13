"""Local diagnostic checks used by the doctor command and dashboard."""

from __future__ import annotations

import os
import shutil
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, List

from kalimind.system.hardware import collect


@dataclass
class DiagnosticCheck:
    name: str
    status: str  # "ok" | "warn" | "fail" | "info"
    detail: str
    severity: str = "info"

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "status": self.status,
            "detail": self.detail,
            "severity": self.severity,
        }


def _check(name: str, status: str, detail: str, severity: str = "info") -> DiagnosticCheck:
    return DiagnosticCheck(name=name, status=status, detail=detail, severity=severity)


def _check_python() -> DiagnosticCheck:
    version = sys.version_info
    if version >= (3, 9):
        return _check("python", "ok", f"Python {sys.version.split()[0]}")
    return _check("python", "fail", f"Python {sys.version.split()[0]}; 3.9+ is required", "high")


def _check_disk(info: Any) -> DiagnosticCheck:
    for disk in info.disks:
        if disk.mountpoint in {"/", "/home"}:
            free_gb = disk.free_bytes / (1024 ** 3)
            if free_gb < 1.0:
                return _check("disk_space", "fail", f"{disk.mountpoint} has {free_gb:.2f} GiB free", "high")
            return _check("disk_space", "ok", f"{disk.mountpoint} has {free_gb:.2f} GiB free")
    return _check("disk_space", "warn", "No root or home mount information available")


def _check_memory(info: Any) -> DiagnosticCheck:
    total_gb = info.memory.total_bytes / (1024 ** 3)
    return _check("memory", "ok", f"{total_gb:.1f} GiB total, {info.memory.used_percent:.1f}% used")


def _check_gpu(info: Any) -> DiagnosticCheck:
    gpu = info.gpu
    if gpu.vendor == "nvidia":
        return _check("gpu", "ok", f"{gpu.name}; driver {gpu.driver_version or 'unknown'}")
    if gpu.vendor == "intel":
        return _check("gpu", "info", f"{gpu.name}; CPU/integrated inference fallback")
    return _check("gpu", "info", "No NVIDIA or Intel GPU detected; CPU-only inference")


def _check_ollama() -> DiagnosticCheck:
    try:
        with urllib.request.urlopen("http://127.0.0.1:11434/api/version", timeout=1.5) as response:
            if response.status == 200:
                return _check("ollama", "ok", "Ollama API reachable on 127.0.0.1:11434")
    except (urllib.error.URLError, OSError, ValueError):
        pass
    return _check("ollama", "warn", "Ollama not reachable; local inference requires an available backend")


def _check_llama_server() -> DiagnosticCheck:
    path = shutil.which("llama-server")
    if path:
        return _check("llama_cpp", "ok", f"llama-server found at {path}")
    return _check("llama_cpp", "info", "llama.cpp server not found; GGUF models remain documentation-only")


def _check_docker() -> DiagnosticCheck:
    if not shutil.which("docker"):
        return _check("docker", "info", "Docker not installed")
    try:
        import subprocess

        result = subprocess.run(["docker", "info"], capture_output=True, text=True, timeout=5)
        if result.returncode == 0:
            return _check("docker", "ok", "Docker daemon reachable")
        return _check("docker", "warn", "Docker installed but daemon not reachable")
    except (OSError, subprocess.SubprocessError):
        return _check("docker", "warn", "Docker installed; daemon status unknown")


def _check_git() -> DiagnosticCheck:
    if not shutil.which("git"):
        return _check("git", "info", "Git not installed")
    try:
        import subprocess

        name = subprocess.run(
            ["git", "config", "--global", "user.name"], capture_output=True, text=True, timeout=3
        ).stdout.strip()
        email = subprocess.run(
            ["git", "config", "--global", "user.email"], capture_output=True, text=True, timeout=3
        ).stdout.strip()
        if name and email:
            return _check("git", "ok", f"Git identity configured ({name} <{email}>)")
        return _check("git", "warn", "Git identity not configured globally")
    except (OSError, subprocess.SubprocessError):
        return _check("git", "warn", "Git identity could not be read")


def _check_sudo() -> DiagnosticCheck:
    if os.geteuid() == 0:
        return _check("sudo", "info", "Running as root; the application prefers a non-root user")
    if shutil.which("sudo"):
        return _check("sudo", "ok", "sudo available; passwords are never stored")
    return _check("sudo", "warn", "sudo not found; privileged operations are unavailable")


def _check_memory_database() -> DiagnosticCheck:
    try:
        from kalimind.memory.database import MemoryDatabase

        db = MemoryDatabase(":memory:")
        count = db.count()
        db.close()
        return _check("memory_database", "ok", f"SQLite available ({count} entries in isolated test database)")
    except Exception as exc:
        return _check("memory_database", "fail", f"SQLite unavailable: {exc}", "high")


def _check_models() -> DiagnosticCheck:
    try:
        from kalimind.inference.ollama_backend import OllamaBackend

        backend = OllamaBackend()
        models = backend.list_models()
        if models:
            return _check("models", "ok", f"{len(models)} local model(s) available")
        return _check("models", "warn", "No local models listed by the active backend")
    except Exception:
        return _check("models", "info", "No model inventory available")


def run_diagnostics() -> List[DiagnosticCheck]:
    checks: List[DiagnosticCheck] = []
    try:
        info = collect()
        checks.extend(
            [
                _check_python(),
                _check_disk(info),
                _check_memory(info),
                _check_gpu(info),
                _check_ollama(),
                _check_llama_server(),
                _check_docker(),
                _check_git(),
                _check_sudo(),
                _check_memory_database(),
                _check_models(),
            ]
        )
    except Exception as exc:
        checks.append(_check("system_probe", "fail", f"Hardware probe failed: {exc}", "high"))
    return checks


def overall_status(checks: List[DiagnosticCheck]) -> str:
    if any(check.status == "fail" for check in checks):
        return "fail"
    if any(check.status == "warn" for check in checks):
        return "warn"
    return "ok"
