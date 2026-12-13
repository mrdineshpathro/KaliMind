"""Postcondition verification for completed plan steps."""

from __future__ import annotations

from kalimind.core.executor import CommandExecutor, ExecutionResult
from kalimind.core.models import PlanStep, VerificationResult


class VerificationAgent:
    """Run read-only probes to decide whether a step achieved its goal."""

    def __init__(self, executor: CommandExecutor) -> None:
        self.executor = executor

    def verify(self, step: PlanStep, result: ExecutionResult) -> VerificationResult:
        checks: list[str] = []
        notes: list[str] = []
        if not result.ok:
            return VerificationResult(
                passed=False,
                verified=False,
                checks=checks,
                notes="The step command failed; postcondition checks were not run.",
            )
        if result.metadata.get("dry_run"):
            return VerificationResult(
                passed=True,
                verified=False,
                checks=["dry-run"],
                notes="dry-run: postcondition probe not executed",
            )
        probe = step.verification
        if probe is None:
            return VerificationResult(
                passed=True,
                verified=False,
                checks=["exit code 0"],
                notes="No independent probe was configured; success is inferred from the exit code.",
            )
        probe_spec = probe.command
        if probe_spec is None:
            return VerificationResult(
                passed=True,
                verified=False,
                checks=["exit code 0"],
                notes="Probe could not be materialised.",
            )
        probe_result = self.executor.execute(
            probe_spec,
            dry_run=result.metadata.get("dry_run", False),
            approval_granted=True,
        )
        checks.append(f"probe `{probe_spec.command_line}` exited with {probe_result.exit_code}")
        if probe.expect_output_contains:
            missing = [needle for needle in probe.expect_output_contains if needle not in probe_result.stdout]
            if missing:
                notes.append(f"probe output did not contain {missing}")
                return VerificationResult(
                    passed=False,
                    verified=True,
                    checks=checks,
                    notes="; ".join(notes),
                )
        passed = probe_result.ok if probe.expect_exit_zero else not probe_result.ok
        notes.append("postcondition probe succeeded" if passed else "postcondition probe failed")
        return VerificationResult(passed=passed, verified=True, checks=checks, notes="; ".join(notes))
