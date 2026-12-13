"""End-to-end CLI tests using mocked Kali release metadata."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RELEASE = ROOT / "tests" / "fixtures" / "os-release-kali"


def run_cli(*arguments: str, env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
    with tempfile.TemporaryDirectory(prefix="kalimind-test-") as temp:
        environment = os.environ.copy()
        environment.update(
            {
                "KALIMIND_OS_RELEASE_PATH": str(RELEASE),
                "XDG_CONFIG_HOME": str(Path(temp) / "config"),
                "XDG_DATA_HOME": str(Path(temp) / "data"),
                "XDG_STATE_HOME": str(Path(temp) / "state"),
                "XDG_CACHE_HOME": str(Path(temp) / "cache"),
            }
        )
        if env:
            environment.update(env)
        return subprocess.run(
            [sys.executable, "-m", "kalimind", "--no-banner", *arguments],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
            env=environment,
        )


def test_version_command() -> None:
    result = run_cli("version")
    assert result.returncode == 0
    assert "KaliMind AI" in result.stdout


def test_plan_command_is_read_only() -> None:
    result = run_cli("plan", "check my NVIDIA GPU")
    assert result.returncode == 0
    assert "Proposed plan" in result.stdout
    assert "Collect hardware information" in result.stdout


def test_ask_command_returns_a_plan() -> None:
    result = run_cli("ask", "why is my internet not working")
    assert result.returncode == 0
    assert "Category: network" in result.stdout


def test_dry_run_executes_nothing() -> None:
    result = run_cli("run", "check my GPU", "--dry-run")
    assert result.returncode == 0
    assert "dry-run" in result.stdout
    assert "completed" in result.stdout


def test_status_json_is_machine_readable() -> None:
    result = run_cli("status", "--json")
    assert result.returncode == 0
    payload = json.loads(result.stdout)
    assert payload["kali_linux"] is True
    assert payload["tool_registry"] >= 18
    assert payload["memory_database"] == "available"


def test_tools_list_does_not_crash() -> None:
    result = run_cli("tools", "list")
    assert result.returncode == 0
    assert "packages" in result.stdout.lower()


def test_memory_stats_is_empty_and_valid() -> None:
    result = run_cli("memory", "stats")
    assert result.returncode == 0
    assert "Category" in result.stdout


def test_doctor_reports_honest_warnings() -> None:
    result = run_cli("doctor")
    assert result.returncode == 0
    assert "WARN" in result.stdout


def test_non_kali_host_is_refused_without_changes(tmp_path) -> None:
    release = tmp_path / "os-release-debian"
    release.write_text(
        'PRETTY_NAME="Debian GNU/Linux 12 (bookworm)"\nID=debian\nVERSION_ID="12"\n',
        encoding="utf-8",
    )
    result = run_cli("plan", "check disk usage", env={"KALIMIND_OS_RELEASE_PATH": str(release)})
    assert result.returncode == 3
    assert "officially supports Kali Linux only" in result.stderr
    assert "No system changes were made" in result.stderr


def test_tools_info_resolves_package_manager_alias() -> None:
    result = run_cli("tools", "info", "apt-get")
    assert result.returncode == 0
    assert "install" in result.stdout
    assert "Search the package index" in result.stdout


def test_plan_surfaces_high_risk_install() -> None:
    result = run_cli("plan", "install nmap")
    assert result.returncode == 0
    assert "Install package" in result.stdout
    assert "HIGH" in result.stdout
