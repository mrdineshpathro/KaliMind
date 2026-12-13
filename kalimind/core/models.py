"""Shared data structures for intents, plans and verification."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Optional

from kalimind.security.policy import CommandSpec, RiskLevel


@dataclass
class Intent:
    """Structured interpretation of a natural-language request."""

    objective: str
    category: str
    language: str = "en"
    entities: dict[str, list[str]] = field(default_factory=dict)
    context: dict[str, Any] = field(default_factory=dict)
    risk_hint: RiskLevel = RiskLevel.LOW
    requires_clarification: bool = False
    clarification_question: str = ""
    expected_output: str = ""
    constraints: list[str] = field(default_factory=list)
    raw_text: str = ""
    confidence: float = 0.5

    def entity(self, name: str, default: str = "") -> str:
        values = self.entities.get(name) or []
        return values[0] if values else default

    def to_dict(self) -> dict[str, Any]:
        return {
            "objective": self.objective,
            "category": self.category,
            "language": self.language,
            "entities": dict(self.entities),
            "context": dict(self.context),
            "risk_hint": self.risk_hint.value,
            "requires_clarification": self.requires_clarification,
            "clarification_question": self.clarification_question,
            "expected_output": self.expected_output,
            "constraints": list(self.constraints),
            "confidence": self.confidence,
        }


@dataclass
class VerificationProbe:
    """A read-only postcondition check attached to a plan step."""

    tool: str
    action: str
    arguments: dict[str, Any] = field(default_factory=dict)
    command: Optional[CommandSpec] = None
    expect_exit_zero: bool = True
    expect_output_contains: tuple[str, ...] = ()
    description: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "tool": self.tool,
            "action": self.action,
            "arguments": dict(self.arguments),
            "command_line": self.command.command_line if self.command else None,
            "expect_exit_zero": self.expect_exit_zero,
            "expect_output_contains": list(self.expect_output_contains),
            "description": self.description,
        }


@dataclass
class PlanStep:
    """One bounded, verifiable step in a task plan."""

    index: int
    title: str
    description: str
    command: Optional[CommandSpec] = None
    risk: RiskLevel = RiskLevel.LOW
    requires_approval: bool = False
    verification: Optional[VerificationProbe] = None
    retryable: bool = False
    optional: bool = False
    expected_changes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "title": self.title,
            "description": self.description,
            "command": self.command.to_dict() if self.command else None,
            "risk": self.risk.value,
            "requires_approval": self.requires_approval,
            "verification": self.verification.to_dict() if self.verification else None,
            "retryable": self.retryable,
            "optional": self.optional,
            "expected_changes": self.expected_changes,
        }


@dataclass
class Plan:
    intent: Intent
    steps: list[PlanStep]
    summary: str
    assumptions: list[str] = field(default_factory=list)
    estimated_risk: RiskLevel = RiskLevel.LOW
    requires_approval: bool = False
    clarifications: list[str] = field(default_factory=list)
    memory_hints: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "summary": self.summary,
            "estimated_risk": self.estimated_risk.value,
            "requires_approval": self.requires_approval,
            "assumptions": list(self.assumptions),
            "memory_hints": list(self.memory_hints),
            "steps": [step.to_dict() for step in self.steps],
        }


@dataclass
class VerificationResult:
    passed: bool
    verified: bool = False
    checks: list[str] = field(default_factory=list)
    notes: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "passed": self.passed,
            "verified": self.verified,
            "checks": list(self.checks),
            "notes": self.notes,
        }


@dataclass
class StepReport:
    index: int
    title: str
    status: str
    exit_code: Optional[int] = None
    output_summary: str = ""
    verification: Optional[VerificationResult] = None
    error: Optional[str] = None
    retries: int = 0

    def to_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "title": self.title,
            "status": self.status,
            "exit_code": self.exit_code,
            "output_summary": self.output_summary,
            "verification": self.verification.to_dict() if self.verification else None,
            "error": self.error,
            "retries": self.retries,
        }


@dataclass
class TaskReport:
    task_id: str
    status: str
    summary: str
    objective: str
    steps: list[StepReport] = field(default_factory=list)
    duration: float = 0.0
    started_at: str = ""
    finished_at: str = ""
    mode: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "task_id": self.task_id,
            "status": self.status,
            "summary": self.summary,
            "objective": self.objective,
            "steps": [step.to_dict() for step in self.steps],
            "duration": self.duration,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "mode": self.mode,
        }
