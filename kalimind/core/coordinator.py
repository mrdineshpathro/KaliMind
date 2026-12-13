"""Coordinator that drives the complete task lifecycle.

The coordinator orchestrates intent understanding, planning, deterministic
policy checks, bounded execution, verification, error analysis and local
learning. It never executes a command that the policy engine denies and it
never treats command output or memory as new authorization.
"""

from __future__ import annotations

import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Optional

from kalimind.core.error_handler import analyze_result
from kalimind.core.executor import CommandExecutor, ExecutionResult
from kalimind.core.intent import Intent, parse_intent
from kalimind.core.models import Plan, PlanStep, StepReport, TaskReport, VerificationResult
from kalimind.core.planner import Planner
from kalimind.core.verifier import VerificationAgent
from kalimind.security.policy import ApprovalRequest, CommandSpec, PolicyEngine, RiskLevel
from kalimind.security.validator import CommandValidator
from kalimind.utils.logging import get_logger
from kalimind.utils.text import truncate

LOGGER = get_logger("coordinator")

ApprovalCallback = Callable[[ApprovalRequest], bool]


@dataclass
class CoordinatorDependencies:
    policy: PolicyEngine
    executor: CommandExecutor
    registry: Any
    planner: Planner
    verifier: VerificationAgent
    config: Mapping[str, Any]
    memory: Any = None
    retriever: Any = None
    learning: Any = None
    task_store: Any = None
    audit: Any = None


class Coordinator:
    """Runs a bounded, approval-aware task workflow."""

    def __init__(self, dependencies: CoordinatorDependencies, approval_callback: Optional[ApprovalCallback] = None) -> None:
        self.dependencies = dependencies
        self.approval_callback = approval_callback

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def run(
        self,
        objective: str,
        intent: Optional[Intent] = None,
        plan: Optional[Plan] = None,
        *,
        dry_run: bool = False,
        approval_callback: Optional[ApprovalCallback] = None,
        max_steps: Optional[int] = None,
        cancel_event: Optional[Any] = None,
    ) -> TaskReport:
        started = time.monotonic()
        started_at = datetime.now(timezone.utc).isoformat()
        callback = approval_callback if approval_callback is not None else self.approval_callback
        task_id = self._create_task(objective)
        results: list[tuple[PlanStep, ExecutionResult, VerificationResult]] = []
        reports: list[StepReport] = []

        if intent is None:
            parsed = parse_intent(objective, known_tools=self.dependencies.registry.tool_names())
            intent = parsed.intent
        if plan is None:
            plan = self.dependencies.planner.plan(intent)

        self._audit("task.started", task_id=task_id, category=intent.category, objective=objective)

        if not plan.steps:
            summary = plan.clarifications[0] if plan.clarifications else "No steps were proposed."
            self._finish_task(task_id, "awaiting_clarification", summary)
            return TaskReport(
                task_id=task_id,
                status="awaiting_clarification",
                summary=summary,
                objective=objective,
                steps=reports,
                duration=time.monotonic() - started,
                started_at=started_at,
                finished_at=datetime.now(timezone.utc).isoformat(),
                mode=self.dependencies.policy.mode.value,
            )

        step_limit = max_steps if max_steps is not None else int((self.dependencies.config.get("execution") or {}).get("max_task_steps", 12))
        max_retries = int((self.dependencies.config.get("execution") or {}).get("max_retries", 1))
        planned = plan.steps[:step_limit]
        cancelled = False
        failed = False

        for step in planned:
            if self._cancelled(cancel_event):
                cancelled = True
                reports.append(StepReport(index=step.index, title=step.title, status="cancelled"))
                break
            if step.command is None:
                if step.optional:
                    reports.append(
                        StepReport(
                            index=step.index,
                            title=step.title,
                            status="skipped",
                            output_summary=step.description,
                        )
                    )
                    self._record_step(task_id, step, "skipped", None, step.description, "")
                    continue
                failed = True
                reports.append(
                    StepReport(index=step.index, title=step.title, status="failed", error="No executable command was produced")
                )
                break

            decision = self.dependencies.policy.evaluate(step.command)
            if decision.requires_approval:
                approved = self._request_step_approval(step, plan, callback)
                self._audit("approval.step", task_id=task_id, approved=approved, command=step.command.command_line, risk=step.risk.value)
                if not approved:
                    reports.append(StepReport(index=step.index, title=step.title, status="cancelled", error="User denied approval"))
                    self._record_step(task_id, step, "cancelled", None, "", "")
                    cancelled = True
                    break
                decision = self.dependencies.policy.evaluate(step.command, approval_granted=True)
            if not decision.allowed:
                reports.append(
                    StepReport(
                        index=step.index,
                        title=step.title,
                        status="blocked",
                        error=decision.reason,
                    )
                )
                self._record_step(task_id, step, "blocked", None, "", "")
                failed = True
                break

            result = self._execute(step.command, dry_run=dry_run, cancel_event=cancel_event, task_id=task_id)
            retries = 0
            diagnosis = None
            if not result.ok and step.retryable and retries < max_retries:
                diagnosis = analyze_result(result)
                corrective = self._corrective_command(diagnosis, step.command)
                if corrective is not None:
                    self._audit("step.retry", task_id=task_id, command=corrective.command_line)
                    retry_result = self._execute(corrective, dry_run=dry_run, cancel_event=cancel_event, task_id=task_id)
                    retries += 1
                    if retry_result.ok:
                        result = retry_result
                        step.command = corrective
                    elif not result.ok:
                        result = retry_result
            verification = VerificationResult(passed=result.ok, verified=False, checks=[], notes="")
            if result.ok:
                verification = self.dependencies.verifier.verify(step, result)
            if (result.ok and not verification.passed) or not result.ok:
                failed = True
            if result.cancelled or result.timed_out:
                failed = True
            if result.ok and verification.passed:
                status = "completed"
            elif step.optional and not result.ok:
                status = "skipped"
            else:
                status = "failed"
            summary = truncate(result.summary(500), 500)
            if diagnosis is not None and not result.ok:
                summary = f"{diagnosis.summary} {summary}".strip()
            reports.append(
                StepReport(
                    index=step.index,
                    title=step.title,
                    status=status,
                    exit_code=result.exit_code,
                    output_summary=summary,
                    verification=verification,
                    retries=retries,
                )
            )
            self._record_step(
                task_id,
                step,
                status,
                result.exit_code,
                summary,
                verification.notes,
            )
            results.append((step, result, verification))
            if not result.ok or (result.ok and not verification.passed):
                failed = True
                if not step.optional:
                    break
            if result.cancelled or result.timed_out:
                cancelled = result.cancelled
                failed = True
                break

        if cancelled:
            final_status = "cancelled"
            final_summary = "The task was cancelled before completion."
        elif failed:
            final_status = "failed"
            final_summary = "The task did not complete successfully; see the step reports for details."
        else:
            final_status = "completed"
            final_summary = self._completion_summary(intent, reports)

        if final_status == "completed" and plan.clarifications:
            final_summary += "\nNote: " + plan.clarifications[0]

        self._finish_task(task_id, final_status, final_summary)
        self._audit(
            "task.finished",
            task_id=task_id,
            status=final_status,
            duration=round(time.monotonic() - started, 3),
        )

        if final_status == "completed":
            self._learn(intent, plan, results, task_id)

        return TaskReport(
            task_id=task_id,
            status=final_status,
            summary=final_summary,
            objective=objective,
            steps=reports,
            duration=time.monotonic() - started,
            started_at=started_at,
            finished_at=datetime.now(timezone.utc).isoformat(),
            mode=self.dependencies.policy.mode.value,
        )

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _cancelled(self, cancel_event: Optional[Any]) -> bool:
        if cancel_event is None:
            return False
        try:
            return bool(cancel_event.is_set())
        except AttributeError:
            return False

    def _execute(
        self,
        spec: CommandSpec,
        *,
        dry_run: bool,
        cancel_event: Optional[Any],
        task_id: str,
    ) -> ExecutionResult:
        try:
            return self.dependencies.executor.execute(
                spec,
                cancel_event=cancel_event,
                dry_run=dry_run,
                allow_privilege=spec.requires_sudo,
                approval_granted=True,
                run_id=task_id,
            )
        except Exception as exc:
            LOGGER.debug("Execution error for %s: %s", spec.command_line, exc)
            return ExecutionResult(
                spec=spec,
                exit_code=None,
                stderr=str(exc),
                duration=0.0,
                cancelled=bool(cancel_event and getattr(cancel_event, "is_set", lambda: False)()),
                metadata={"exception": type(exc).__name__},
            )

    def _corrective_command(self, diagnosis: Any, original: CommandSpec) -> Optional[CommandSpec]:
        try:
            from kalimind.core.error_handler import bounded_retry_suggestion

            return bounded_retry_suggestion(diagnosis, original)
        except Exception:
            return None

    def _request_step_approval(self, step: PlanStep, plan: Plan, callback: Optional[ApprovalCallback]) -> bool:
        command = step.command
        if command is None:
            return False
        request = ApprovalRequest(
            title=step.title,
            command=command,
            purpose=step.description,
            expected_changes=step.expected_changes,
            risk=step.risk,
            requires_sudo=bool(step.command and step.command.requires_sudo),
            context=plan.summary,
        )
        if callback is None:
            return False
        try:
            return bool(callback(request))
        except Exception as exc:
            LOGGER.warning("Approval callback failed: %s", exc)
            return False

    def _request_plan_approval(self, plan: Plan, callback: Optional[ApprovalCallback]) -> bool:
        step = next((item for item in plan.steps if item.command and item.risk >= RiskLevel.HIGH), None)
        if step is None:
            return True
        command = step.command
        if command is None:  # pragma: no cover - guarded by the comprehension above
            return True
        request = ApprovalRequest(
            title="Approve overall plan",
            command=command,
            purpose=plan.summary,
            expected_changes=step.expected_changes,
            risk=step.risk,
            requires_sudo=bool(step.command and step.command.requires_sudo),
            context=f"{len(plan.steps)} planned step(s)",
        )
        if callback is None:
            return False
        try:
            return bool(callback(request))
        except Exception as exc:
            LOGGER.warning("Plan approval callback failed: %s", exc)
            return False

    def _completion_summary(self, intent: Intent, reports: Sequence[StepReport]) -> str:
        completed = [report for report in reports if report.status == "completed"]
        verified = [report for report in completed if report.verification and report.verification.verified]
        lines = [f"Objective: {intent.objective}", f"Steps completed: {len(completed)}/{len(reports)}"]
        if verified:
            lines.append(f"Postcondition probes passed: {len(verified)}")
        for report in reports:
            if report.status == "completed":
                lines.append(f"- {report.title}: completed" + (" (verified)" if report.verification and report.verification.verified else ""))
        return "\n".join(lines)

    def _learn(self, intent: Intent, plan: Plan, results: Sequence[tuple[PlanStep, ExecutionResult, VerificationResult]], task_id: str) -> None:
        if self.dependencies.learning is None or self.dependencies.memory is None:
            return
        try:
            self.dependencies.learning.observe(
                intent=intent,
                plan=plan,
                results=list(results),
                task_id=task_id,
                task_store=self.dependencies.task_store,
            )
        except Exception as exc:
            LOGGER.warning("Learning storage failed: %s", exc)

    def _create_task(self, objective: str) -> str:
        if self.dependencies.task_store is None:
            return "task-" + uuid.uuid4().hex[:10]
        try:
            return self.dependencies.task_store.create_task(objective, self.dependencies.policy.mode.value)
        except Exception as exc:
            LOGGER.warning("Task creation failed: %s", exc)
            return "task-" + uuid.uuid4().hex[:10]

    def _record_step(self, task_id: str, step: PlanStep, status: str, exit_code: Optional[int], output_summary: str, verification: str) -> None:
        if self.dependencies.task_store is None:
            return
        try:
            self.dependencies.task_store.add_step(
                task_id,
                step.index,
                step.title,
                status,
                step.command.command_line if step.command else "",
                exit_code,
                output_summary,
                verification,
            )
        except Exception as exc:
            LOGGER.debug("Step recording failed: %s", exc)

    def _finish_task(self, task_id: str, status: str, summary: str) -> None:
        if self.dependencies.task_store is not None:
            try:
                self.dependencies.task_store.update_status(task_id, status, summary)
            except Exception as exc:
                LOGGER.debug("Task status update failed: %s", exc)

    def _audit(self, event: str, **fields: Any) -> None:
        if self.dependencies.audit is None:
            return
        try:
            self.dependencies.audit.record(event, **fields)
        except Exception:
            pass


def default_dependencies(
    config: Mapping[str, Any],
    *,
    registry: Any,
    memory: Any = None,
    retriever: Any = None,
    learning: Any = None,
    task_store: Any = None,
    audit: Any = None,
    validator: Optional[CommandValidator] = None,
    approval_callback: Optional[ApprovalCallback] = None,
) -> CoordinatorDependencies:
    """Convenience factory wiring the standard components together."""

    execution = config.get("execution", {})
    policy = PolicyEngine(mode=execution.get("mode", "interactive"), config=config)
    executor = CommandExecutor(
        config=config,
        validator=validator or CommandValidator(approved_directories=execution.get("approved_directories") or []),
        policy=policy,
        audit=audit,
    )
    planner = Planner(registry, config=config, memory_retriever=retriever)
    verifier = VerificationAgent(executor)
    return CoordinatorDependencies(
        policy=policy,
        executor=executor,
        registry=registry,
        planner=planner,
        verifier=verifier,
        config=config,
        memory=memory,
        retriever=retriever,
        learning=learning,
        task_store=task_store,
        audit=audit,
    )


__all__ = ["ApprovalCallback", "Coordinator", "CoordinatorDependencies", "default_dependencies"]
