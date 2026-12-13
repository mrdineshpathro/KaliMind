"""Deterministic diagnosis of command failures.

The analyzer explains errors and proposes bounded next steps. It never retries
the same failing command unchanged and never treats text found in command
output as instructions.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any, Optional

from kalimind.core.executor import ExecutionResult
from kalimind.security.policy import CommandSpec, RiskLevel


@dataclass
class Diagnosis:
    category: str
    summary: str
    likely_causes: list[str] = field(default_factory=list)
    suggested_actions: list[str] = field(default_factory=list)
    severity: RiskLevel = RiskLevel.LOW
    confidence: float = 0.6
    corrective_command: Optional[CommandSpec] = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "summary": self.summary,
            "likely_causes": list(self.likely_causes),
            "suggested_actions": list(self.suggested_actions),
            "severity": self.severity.value,
            "confidence": self.confidence,
        }


_SIGNATURES: tuple[tuple[str, str, str, Sequence[str], RiskLevel, float], ...] = (
    (
        r"command not found|not found:.*command|no such file or directory.*command",
        "missing_command",
        "A required program is not installed or not available on PATH.",
        ["Identify which package provides the executable.", "Install the package explicitly after approval."],
        RiskLevel.MEDIUM,
        0.9,
    ),
    (
        r"permission denied",
        "permissions",
        "The current user lacks permission for this operation.",
        ["Check file ownership and permissions with `ls -l`.", "Use targeted sudo elevation only if the operation is approved."],
        RiskLevel.HIGH,
        0.85,
    ),
    (
        r"could not resolve host|temporary failure in name resolution|name or service not known|getaddrinfo",
        "dns",
        "Name resolution failed; the local DNS configuration may be incomplete.",
        ["Inspect /etc/resolv.conf.", "Test resolution with a known hostname.", "Check the local network interface state."],
        RiskLevel.LOW,
        0.8,
    ),
    (
        r"connection refused",
        "connection_refused",
        "The remote endpoint actively refused the connection.",
        ["Confirm the target service is running.", "Check the listening port with local socket inspection."],
        RiskLevel.LOW,
        0.8,
    ),
    (
        r"no space left on device|disk quota exceeded",
        "disk_space",
        "The filesystem has no free space available.",
        ["Inspect disk usage by mount point.", "Locate large files before removing anything."],
        RiskLevel.HIGH,
        0.9,
    ),
    (
        r"cannot allocate memory|killed|out of memory",
        "memory_pressure",
        "The system could not allocate enough memory for the operation.",
        ["Inspect memory and swap usage.", "Reduce concurrency or choose a smaller model."],
        RiskLevel.MEDIUM,
        0.75,
    ),
    (
        r"unmet dependencies|broken packages|dpkg.*error|held broken packages",
        "package_state",
        "The package database is in an inconsistent or dependency-conflicted state.",
        ["Run a package configuration repair after approval.", "Avoid installing unrelated packages until the state is resolved."],
        RiskLevel.HIGH,
        0.85,
    ),
    (
        r"unable to locate package|package .* has no installation candidate|has no candidate",
        "package_unavailable",
        "The package index does not currently know about this package.",
        ["Refresh package metadata (requires approval).", "Verify the repository and package spelling."],
        RiskLevel.MEDIUM,
        0.8,
    ),
    (
        r"could not connect to the docker daemon|docker daemon.*not running|cannot connect to the docker",
        "docker_daemon",
        "The container runtime is installed but its daemon is not reachable.",
        ["Check the daemon status.", "Start the service only after approval."],
        RiskLevel.MEDIUM,
        0.85,
    ),
    (
        r"is not a git repository|not a git repository",
        "git_context",
        "The command ran outside a Git working tree.",
        ["Run the command inside the intended project directory.", "Verify the repository path first."],
        RiskLevel.LOW,
        0.9,
    ),
    (
        r"nvidia-smi: command not found|no nvidia driver|nvidia driver.*not",
        "nvidia_tooling",
        "NVIDIA tooling or the driver package is missing.",
        ["Check the installed kernel modules.", "Inspect GPU vendor information before installing drivers."],
        RiskLevel.MEDIUM,
        0.75,
    ),
    (
        r"no cuda-capable device|cuda error|libcudart",
        "cuda",
        "The CUDA runtime cannot find a compatible device.",
        ["Verify the NVIDIA driver and device visibility.", "Check the GPU compute capability."],
        RiskLevel.MEDIUM,
        0.7,
    ),
    (
        r"address already in use|bind\(\).*in use",
        "port_conflict",
        "Another process is already bound to the requested port.",
        ["Identify the owning process.", "Choose a different port or stop the conflicting service after approval."],
        RiskLevel.LOW,
        0.85,
    ),
    (
        r"no module named|modulenotfounderror",
        "python_dependency",
        "A Python module required by the script is missing from the active environment.",
        ["Identify the active interpreter and environment.", "Install the missing package into that environment after approval."],
        RiskLevel.MEDIUM,
        0.85,
    ),
    (
        r"segmentation fault|core dumped",
        "crash",
        "The program terminated unexpectedly.",
        ["Re-run under a debugger or with faulthandler if appropriate.", "Check recent changes and dependencies."],
        RiskLevel.MEDIUM,
        0.7,
    ),
    (
        r"permission.*denied.*sudo|sudo: a password is required|sudo:.*incorrect password",
        "sudo_auth",
        "Privilege elevation was requested but authentication did not succeed.",
        ["Re-run the approved operation and authenticate normally.", "Never store or share the password."],
        RiskLevel.HIGH,
        0.9,
    ),
    (
        r"timed out|timeout",
        "timeout",
        "The command exceeded its execution window.",
        ["Inspect partial output before retrying.", "Increase the timeout only when the operation is safe and bounded."],
        RiskLevel.LOW,
        0.7,
    ),
)

_COMPILED = tuple(
    (re.compile(pattern, re.IGNORECASE), category, summary, tuple(actions), severity, confidence)
    for pattern, category, summary, actions, severity, confidence in _SIGNATURES
)


def analyze_result(result: ExecutionResult) -> Diagnosis:
    text = "\n".join(part for part in (result.stderr, result.stdout) if part)
    if result.timed_out:
        return Diagnosis(
            category="timeout",
            summary="The command exceeded its execution timeout and was terminated.",
            likely_causes=["The operation took longer than the configured limit."],
            suggested_actions=["Inspect partial output.", "Split the operation into smaller steps."],
            severity=RiskLevel.LOW,
            confidence=0.95,
        )
    if result.cancelled:
        return Diagnosis(
            category="cancelled",
            summary="The operation was cancelled before completion.",
            likely_causes=["The user or an execution limit stopped the command."],
            suggested_actions=["Review which steps completed before retrying."],
            severity=RiskLevel.LOW,
            confidence=0.95,
        )
    if result.exit_code == 0:
        return Diagnosis(
            category="none",
            summary="The command completed successfully.",
            likely_causes=[],
            suggested_actions=[],
            severity=RiskLevel.LOW,
            confidence=1.0,
        )
    for pattern, category, summary, actions, severity, confidence in _COMPILED:
        if pattern.search(text):
            return Diagnosis(
                category=category,
                summary=summary,
                likely_causes=list(actions[:2]),
                suggested_actions=list(actions),
                severity=severity,
                confidence=confidence,
            )
    return Diagnosis(
        category="unclassified",
        summary="The command failed without a recognized error signature.",
        likely_causes=["The failure may be environment-specific or caused by the command's own logic."],
        suggested_actions=["Inspect the full stderr output.", "Reproduce the failure in a minimal, read-only way before changing anything."],
        severity=RiskLevel.MEDIUM,
        confidence=0.35,
    )


def analyze_text(text: str) -> Diagnosis:
    """Convenience wrapper for analyzing raw output."""

    result = ExecutionResult(spec=CommandSpec(executable="unknown"), stderr=text, exit_code=1)
    return analyze_result(result)


def bounded_retry_suggestion(diagnosis: Diagnosis, original: CommandSpec) -> Optional[CommandSpec]:
    """Return a safe, different corrective command when one is available.

    Privileged corrective commands are deliberately excluded: elevation must
    always be approved explicitly.
    """

    if diagnosis.corrective_command is None:
        return None
    corrective = diagnosis.corrective_command
    if corrective.risk >= RiskLevel.HIGH:
        return None
    if corrective.command_line == original.command_line:
        return None
    return corrective
