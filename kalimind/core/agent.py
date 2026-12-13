"""High-level agent facade used by both the CLI and the TUI."""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any, Optional

from kalimind.core.coordinator import ApprovalCallback, Coordinator, default_dependencies
from kalimind.core.intent import Intent, parse_intent
from kalimind.core.models import Plan, TaskReport
from kalimind.core.planner import Planner
from kalimind.security.permissions import require_non_root
from kalimind.utils.logging import get_logger

LOGGER = get_logger("agent")


@dataclass
class AgentResponse:
    kind: str  # "answer" | "plan" | "execution"
    text: str
    intent: Optional[Intent] = None
    plan: Optional[Plan] = None
    report: Optional[TaskReport] = None
    mode: str = "chat"
    model_used: Optional[str] = None
    metadata: dict[str, Any] = field(default_factory=dict)
    model_text: Optional[str] = None
    deterministic_text: str = ""
    streamed: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "text": self.text,
            "mode": self.mode,
            "model_used": self.model_used,
            "intent": self.intent.to_dict() if self.intent else None,
            "plan": self.plan.to_dict() if self.plan else None,
            "report": self.report.to_dict() if self.report else None,
        }


class Agent:
    """Deterministic orchestration plus optional model-assisted explanations."""

    def __init__(
        self,
        config: Mapping[str, Any],
        coordinator: Optional[Coordinator] = None,
        registry: Any = None,
        runtime: Any = None,
    ) -> None:
        self.config = dict(config)
        self.registry = registry
        self.runtime = runtime
        self.coordinator: Optional[Coordinator]
        if coordinator is not None:
            self.coordinator = coordinator
        elif registry is not None:
            self.coordinator = Coordinator(default_dependencies(self.config, registry=registry))
        else:
            self.coordinator = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def respond(
        self,
        text: str,
        *,
        mode: Optional[str] = None,
        dry_run: bool = False,
        approval_callback: Optional[ApprovalCallback] = None,
        cancel_event: Optional[Any] = None,
        stream_callback: Optional[Callable[[str], None]] = None,
    ) -> AgentResponse:
        require_non_root()
        selected_mode = mode or self.config.get("execution", {}).get("mode", "interactive")
        intent = parse_intent(text, known_tools=self.registry.tool_names() if self.registry else None).intent
        planner = Planner(self.registry, config=self.config) if self.registry is not None else None
        plan = planner.plan(intent) if planner is not None else None

        if selected_mode in {"chat", "suggest", "plan"}:
            return self._answer_response(intent, plan, selected_mode, stream_callback=stream_callback)

        if self.coordinator is None:
            return AgentResponse(
                kind="answer",
                text="The execution coordinator is unavailable in this configuration.",
                intent=intent,
                plan=plan,
                mode=selected_mode,
            )
        report = self.coordinator.run(
            text,
            intent=intent,
            plan=plan,
            dry_run=dry_run,
            approval_callback=approval_callback,
            cancel_event=cancel_event,
        )
        return AgentResponse(
            kind="execution",
            text=report.summary,
            intent=intent,
            plan=plan,
            report=report,
            mode=selected_mode,
        )

    # ------------------------------------------------------------------
    # Explanation paths
    # ------------------------------------------------------------------

    def _answer_response(
        self,
        intent: Intent,
        plan: Optional[Plan],
        mode: str,
        *,
        stream_callback: Optional[Callable[[str], None]] = None,
    ) -> AgentResponse:
        deterministic = self._deterministic_explanation(intent, plan)
        model_text = None
        model_name = None
        streamed = False
        if self.runtime is not None and self.config.get("privacy", {}).get("external_inference", False) is False:
            # Local backends only; external inference must be explicitly enabled.
            selected = self.runtime.selected_model()
            if selected:
                model_name = selected
                prompt = self._explanation_prompt(intent, plan)
                if stream_callback is not None:
                    chunks: list[str] = []
                    try:
                        for chunk in self.runtime.generate_stream(prompt):
                            if chunk:
                                chunks.append(chunk)
                                stream_callback(chunk)
                        model_text = "".join(chunks) or None
                        streamed = bool(chunks)
                    except Exception as exc:
                        LOGGER.debug("Streaming local model explanation failed: %s", exc)
                        model_text = "".join(chunks) or None
                        streamed = bool(chunks)
                else:
                    try:
                        model_text = self.runtime.generate(prompt)
                    except Exception as exc:
                        LOGGER.debug("Local model explanation failed: %s", exc)
                        model_text = None
        text = f"{model_text.strip()}\n\n{deterministic}" if model_text and model_text.strip() else deterministic
        return AgentResponse(
            kind="plan" if mode == "plan" else "answer",
            text=text,
            intent=intent,
            plan=plan,
            mode=mode,
            model_used=model_name,
            model_text=model_text,
            deterministic_text=deterministic,
            streamed=streamed,
        )

    def _deterministic_explanation(self, intent: Intent, plan: Optional[Plan]) -> str:
        lines = [f"Request: {intent.objective}", f"Category: {intent.category}"]
        if intent.requires_clarification:
            lines.append(f"Clarification needed: {intent.clarification_question}")
        if intent.entities.get("packages"):
            lines.append(f"Package: {', '.join(intent.entities['packages'])}")
        if intent.entities.get("services"):
            lines.append(f"Service: {', '.join(intent.entities['services'])}")
        if plan is not None and plan.steps:
            lines.append("")
            lines.append("Proposed plan:")
            for step in plan.steps:
                command = step.command.command_line if step.command else "(no command)"
                lines.append(f"{step.index + 1}. {step.title} [{step.risk.value}] -> {command}")
            if plan.estimated_risk.value in {"HIGH", "BLOCKED"}:
                lines.append("")
                lines.append("This plan contains high-risk steps; nothing has been executed.")
        return "\n".join(lines)

    def _explanation_prompt(self, intent: Intent, plan: Optional[Plan]) -> str:
        steps = "\n".join(
            f"- {step.title}: {step.command.command_line if step.command else 'no command'}"
            for step in (plan.steps if plan else [])
        )
        return (
            "You are KaliMind AI, a local Linux assistant. Explain the following request and its plan in "
            "plain language for a Linux user. Do not invent facts, do not claim commands were executed, "
            "and do not propose unrelated system changes.\n\n"
            f"Request: {intent.objective}\n"
            f"Category: {intent.category}\n"
            f"Risk hint: {intent.risk_hint.value}\n"
            f"Plan:\n{steps}\n\n"
            "Write at most 12 short sentences."
        )


def build_agent(
    config: Mapping[str, Any],
    registry: Any,
    *,
    runtime: Any = None,
    memory: Any = None,
    retriever: Any = None,
    learning: Any = None,
    task_store: Any = None,
    audit: Any = None,
) -> Agent:
    coordinator = Coordinator(
        default_dependencies(
            config,
            registry=registry,
            memory=memory,
            retriever=retriever,
            learning=learning,
            task_store=task_store,
            audit=audit,
        )
    )
    return Agent(config, coordinator=coordinator, registry=registry, runtime=runtime)


__all__ = ["Agent", "AgentResponse", "build_agent"]
