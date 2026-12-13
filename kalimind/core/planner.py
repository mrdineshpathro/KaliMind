"""Deterministic task planning.

Plans are built from validated adapter actions, not from free-form model text.
The planner prefers read-only diagnostics, keeps state-changing steps explicit
and attaches a postcondition probe where one can be constructed safely.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any, Optional

from kalimind.core.intent import Intent
from kalimind.core.models import Plan, PlanStep, VerificationProbe
from kalimind.security.policy import RiskLevel
from kalimind.tools.registry import ToolRegistry, ToolRegistryError


class Planner:
    def __init__(
        self,
        registry: ToolRegistry,
        config: Optional[Mapping[str, Any]] = None,
        memory_retriever: Any = None,
    ) -> None:
        self.registry = registry
        self.config = dict(config or {})
        self.memory_retriever = memory_retriever
        self.max_steps = int((self.config.get("execution") or {}).get("max_task_steps", 12))

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def plan(self, intent: Intent) -> Plan:
        if intent.requires_clarification and not intent.objective:
            return Plan(
                intent=intent,
                steps=[],
                summary="No plan can be built without a concrete request.",
                clarifications=[intent.clarification_question or "Please describe the task."],
            )
        if intent.requires_clarification:
            # Still provide a safe read-only starting point where possible.
            steps = self._safe_diagnostic_steps(intent)
            for position, step in enumerate(steps):
                step.index = position
                if step.command is None:
                    step.optional = True
            return Plan(
                intent=intent,
                steps=steps,
                summary="A clarifying question is required before making changes; read-only diagnostics are safe to run.",
                assumptions=["No state-changing command will be executed without explicit approval."],
                estimated_risk=max((step.risk for step in steps), key=lambda level: level.rank, default=RiskLevel.LOW),
                requires_approval=any(step.requires_approval for step in steps),
                clarifications=[intent.clarification_question],
                memory_hints=list(self._memory_hints(intent)),
            )
        steps = self._plan_steps(intent)
        for position, step in enumerate(steps):
            step.index = position
            if step.command is None:
                step.optional = True
        if len(steps) > self.max_steps:
            steps = steps[: self.max_steps]
        estimated_risk = max((step.risk for step in steps), key=lambda level: level.rank, default=RiskLevel.LOW)
        requires_approval = any(step.requires_approval for step in steps) or estimated_risk >= RiskLevel.HIGH
        return Plan(
            intent=intent,
            steps=steps,
            summary=self._summarize(intent, steps),
            assumptions=[
                "Commands are executed as argument vectors; no shell interpolation is used.",
                "Read-only diagnostics run before any state-changing step.",
            ],
            estimated_risk=estimated_risk,
            requires_approval=requires_approval,
            memory_hints=list(self._memory_hints(intent)),
        )

    # ------------------------------------------------------------------
    # Step construction helpers
    # ------------------------------------------------------------------

    def _add(
        self,
        tool: str,
        action: str,
        arguments: Mapping[str, Any],
        title: str,
        description: str,
        *,
        risk: RiskLevel = RiskLevel.LOW,
        requires_approval: Optional[bool] = None,
        verification: Optional[tuple[str, str, Mapping[str, Any], bool]] = None,
        retryable: bool = False,
        expected_changes: str = "",
        optional: bool = True,
    ) -> PlanStep:
        command = None
        note = ""
        if self.registry.has(tool) and self.registry.available(tool):
            try:
                command = self.registry.build_command(tool, action, arguments)
            except ToolRegistryError as exc:
                note = f"Adapter unavailable: {exc}"
        else:
            note = f"'{tool}' is not installed; this step will be skipped."
        probe = None
        if verification and command is not None:
            probe_tool, probe_action, probe_args, expect_zero = verification
            try:
                probe_command = self.registry.build_command(probe_tool, probe_action, probe_args)
                probe = VerificationProbe(
                    tool=probe_tool,
                    action=probe_action,
                    arguments=dict(probe_args),
                    command=probe_command,
                    expect_exit_zero=expect_zero,
                    description=description,
                )
            except ToolRegistryError:
                probe = None
        return PlanStep(
            index=0,
            title=title,
            description=description + (f" {note}" if note else ""),
            command=command,
            risk=risk,
            requires_approval=(risk.rank >= RiskLevel.HIGH.rank) if requires_approval is None else requires_approval,
            verification=probe,
            retryable=retryable,
            optional=optional,
            expected_changes=expected_changes,
        )

    def _safe_diagnostic_steps(self, intent: Intent) -> list[PlanStep]:
        steps = self._diagnostic_steps(intent)
        return steps[:3]

    # ------------------------------------------------------------------
    # Category plans
    # ------------------------------------------------------------------

    def _plan_steps(self, intent: Intent) -> list[PlanStep]:
        category = intent.category
        if category == "system_info":
            return self._system_info_steps()
        if category == "hardware":
            return self._hardware_steps(intent)
        if category == "packages":
            return self._package_steps(intent)
        if category == "network":
            return self._network_steps(intent)
        if category == "services":
            return self._service_steps(intent)
        if category == "container":
            return self._container_steps(intent)
        if category == "files":
            return self._file_steps(intent)
        if category == "development":
            return self._development_steps(intent)
        if category == "logs":
            return self._log_steps(intent)
        if category == "security":
            return self._security_steps(intent)
        return self._diagnostic_steps(intent)

    def _diagnostic_steps(self, intent: Intent) -> list[PlanStep]:
        steps = [self._add("system", "report", {}, "Collect system information", "Gather a read-only snapshot of OS, CPU, memory, storage and GPU state.")]
        if self.registry.available("network"):
            steps.append(
                self._add(
                    "network",
                    "routes",
                    {},
                    "Inspect routing",
                    "Read the local routing table to identify connectivity problems.",
                )
            )
        return steps

    def _system_info_steps(self) -> list[PlanStep]:
        steps = [
            self._add(
                "system",
                "report",
                {},
                "Collect system information",
                "Read OS, kernel, CPU, memory, storage and GPU details in one read-only snapshot.",
            )
        ]
        if self.registry.available("nvidia-smi"):
            steps.append(
                self._add(
                    "hardware",
                    "gpu",
                    {},
                    "Inspect GPU",
                    "Query NVIDIA driver and GPU state.",
                )
            )
        if self.registry.available("df"):
            steps.append(
                self._add(
                    "files",
                    "disk_usage",
                    {},
                    "Show filesystem usage",
                    "Display mounted filesystems and free space.",
                )
            )
        steps.append(
            PlanStep(
                index=0,
                title="Summarize findings",
                description="Summarise the collected information in plain language.",
            )
        )
        return steps

    def _hardware_steps(self, intent: Intent) -> list[PlanStep]:
        steps = [
            self._add(
                "system",
                "report",
                {},
                "Collect hardware information",
                "Read CPU, memory, storage and GPU state.",
            )
        ]
        lowered = intent.raw_text.lower()
        if any(term in lowered for term in ("gpu", "nvidia", "cuda", "vram", "driver")):
            if self.registry.available("nvidia-smi"):
                steps.append(
                    self._add(
                        "hardware",
                        "gpu",
                        {},
                        "Inspect NVIDIA GPU",
                        "Query GPU model, driver version and utilisation.",
                    )
                )
            elif self.registry.available("lspci"):
                steps.append(
                    self._add(
                        "hardware",
                        "pci_devices",
                        {},
                        "Inspect PCI devices",
                        "List PCI devices to identify graphics hardware.",
                    )
                )
        if any(term in lowered for term in ("cpu", "processor", "thread")):
            if self.registry.available("lscpu"):
                steps.append(
                    self._add("hardware", "cpu", {}, "Inspect CPU", "Read CPU model and topology.")
                )
        if any(term in lowered for term in ("memory", "ram", "free")):
            if self.registry.available("free"):
                steps.append(
                    self._add("hardware", "memory", {}, "Inspect memory", "Read total and used memory.")
                )
        if any(term in lowered for term in ("disk", "storage", "space", "filesystem")):
            if self.registry.available("df"):
                steps.append(
                    self._add("files", "disk_usage", {}, "Inspect storage", "Show filesystem capacity.")
                )
        if any(term in lowered for term in ("temperature", "thermal", "fan")):
            if self.registry.available("sensors"):
                steps.append(
                    self._add("hardware", "sensors", {}, "Read temperature sensors", "Read available hwmon sensors.")
                )
        steps.append(
            PlanStep(
                index=0,
                title="Explain findings",
                description="Explain what the collected hardware information means and whether anything looks unhealthy.",
            )
        )
        return steps

    def _package_steps(self, intent: Intent) -> list[PlanStep]:
        packages = intent.entities.get("packages") or []
        package = packages[0] if packages else ""
        lowered = intent.raw_text.lower()
        if not package:
            return [
                PlanStep(
                    index=0,
                    title="Ask for package name",
                    description="No package name was supplied; clarify before proposing an installation.",
                )
            ]
        if re_search(lowered, r"\b(uninstall|remove|purge)\b"):
            if self.registry.available("apt-get"):
                steps = [
                    self._add("packages", "installed", {"package": package}, "Check current state", "Verify whether the package is installed."),
                    self._add("packages", "simulate_remove", {"package": package}, "Preview removal", "Simulate removal and show which packages would be affected."),
                    self._add(
                        "packages",
                        "remove",
                        {"package": package},
                        "Remove package",
                        "Remove the package. This changes the system and requires approval.",
                        risk=RiskLevel.HIGH,
                        expected_changes=f"Removes '{package}' and its unneeded dependencies.",
                    ),
                ]
                steps.append(
                    self._add(
                        "packages",
                        "installed",
                        {"package": package},
                        "Verify removal",
                        "Confirm the package is no longer installed.",
                        verification=("packages", "installed", {"package": package}, False),
                        optional=False,
                    )
                )
                return steps
        if re_search(lowered, r"\b(upgrade)\b"):
            return self._upgrade_steps()
        if re_search(lowered, r"\b(update)\b") and not re_search(lowered, r"\b(install|upgrade)\b"):
            return [
                self._add("packages", "update_index", {}, "Refresh package index", "Update APT package metadata (requires approval).", risk=RiskLevel.HIGH, optional=False),
                self._add("packages", "check", {}, "Validate package state", "Run APT consistency checks."),
            ]
        # Install path
        steps = [
            self._add("packages", "installed", {"package": package}, "Check current state", "Verify whether the package is already installed."),
            self._add("packages", "policy", {"package": package}, "Check availability", "Look up the candidate version and repository."),
            self._add("packages", "simulate_install", {"package": package}, "Preview changes", "Simulate the installation and list affected packages."),
            self._add(
                "packages",
                "install",
                {"package": package},
                "Install package",
                "Install the package. This changes the system and requires approval.",
                risk=RiskLevel.HIGH,
                expected_changes=f"Installs '{package}' and any required dependencies.",
                optional=False,
            ),
        ]
        steps.append(
            self._add(
                "packages",
                "installed",
                {"package": package},
                "Verify installation",
                "Confirm the package is installed and report its version.",
                verification=("packages", "installed", {"package": package}, True),
                optional=False,
            )
        )
        return steps

    def _upgrade_steps(self) -> list[PlanStep]:
        steps = [
            self._add("packages", "update_index", {}, "Refresh package index", "Update APT package metadata (requires approval).", risk=RiskLevel.HIGH, optional=False),
            self._add("packages", "simulate_upgrade", {}, "Preview upgrades", "Show which installed packages would be upgraded."),
            self._add(
                "packages",
                "upgrade",
                {"package": None},
                "Upgrade installed packages",
                "Upgrade installed packages. This changes the system and requires approval.",
                risk=RiskLevel.HIGH,
                expected_changes="Upgrades installed packages according to the current APT policy.",
                optional=False,
            ),
            self._add("packages", "check", {}, "Validate package state", "Run APT consistency checks after the upgrade.", optional=False),
        ]
        return steps

    def _network_steps(self, intent: Intent) -> list[PlanStep]:
        steps = [
            self._add(
                "system",
                "network",
                {},
                "Collect network summary",
                "Read interfaces, addresses and routing state.",
            ),
            self._add(
                "network",
                "dns_config",
                {},
                "Inspect DNS configuration",
                "Show the configured name servers.",
            ),
        ]
        host = intent.entity("hosts") or "example.com"
        steps.append(
            self._add(
                "network",
                "resolve",
                {"host": host},
                "Resolve a hostname",
                f"Test name resolution for {host}.",
                risk=RiskLevel.MEDIUM,
            )
        )
        if self.registry.available("ip"):
            steps.append(
                self._add(
                    "network",
                    "addresses",
                    {},
                    "List interface addresses",
                    "Show assigned IPv4 and IPv6 addresses.",
                )
            )
            steps.append(
                self._add(
                    "network",
                    "routes",
                    {},
                    "Show routes",
                    "Display the IPv4 and IPv6 routing tables.",
                )
            )
        if self.registry.available("ping"):
            steps.append(
                self._add(
                    "network",
                    "ping",
                    {"host": "1.1.1.1", "count": 3, "timeout": 2},
                    "Test external reachability",
                    "Send a small number of ICMP echo requests to a public resolver.",
                    risk=RiskLevel.MEDIUM,
                )
            )
        if self.registry.available("ss"):
            steps.append(
                self._add(
                    "network",
                    "listening",
                    {},
                    "List listening sockets",
                    "Show local listening TCP/UDP sockets.",
                )
            )
        steps.append(
            PlanStep(
                index=0,
                title="Explain findings",
                description="Explain the connectivity findings and propose the least invasive next step.",
            )
        )
        return steps

    def _service_steps(self, intent: Intent) -> list[PlanStep]:
        units = intent.entities.get("services") or []
        if not units:
            return [
                PlanStep(
                    index=0,
                    title="Ask which service",
                    description="Specify the service unit to inspect (for example ssh.service or docker.service).",
                )
            ]
        unit = units[0]
        steps = [
            self._add("services", "is_active", {"unit": unit}, "Check service state", "Report whether the unit is currently active."),
            self._add("services", "status", {"unit": unit}, "Show service status", "Display recent service status information."),
            self._add("services", "logs", {"unit": unit, "lines": 50}, "Read recent logs", "Show the last log lines for the unit."),
        ]
        lowered = intent.raw_text.lower()
        if any(verb in lowered for verb in ("restart", "start", "stop", "reload", "enable", "disable")):
            verb = "restart" if "restart" in lowered else ("start" if "start" in lowered else "stop")
            steps.append(
                self._add(
                    "services",
                    verb,
                    {"unit": unit},
                    f"{verb.capitalize()} service",
                    f"{verb.capitalize()} the service. This changes system state and requires approval.",
                    risk=RiskLevel.HIGH,
                    expected_changes=f"The '{unit}' unit will be {verb}ed.",
                    optional=False,
                )
            )
        steps.append(
            self._add(
                "services",
                "is_active",
                {"unit": unit},
                "Verify service state",
                "Confirm the resulting unit state.",
                verification=("services", "is_active", {"unit": unit}, True),
                optional=False,
            )
        )
        return steps

    def _container_steps(self, intent: Intent) -> list[PlanStep]:
        lowered = intent.raw_text.lower()
        steps = [
            self._add("containers", "version", {}, "Check runtime version", "Show the container runtime version."),
            self._add("containers", "list", {}, "List containers", "Show running containers."),
        ]
        if self.registry.available("docker"):
            steps.append(self._add("containers", "info", {}, "Show runtime information", "Summarise daemon, storage and networking state."))
        container = intent.entity("services") or ""
        if container and any(verb in lowered for verb in ("logs", "log")):
            steps.append(
                self._add("containers", "logs", {"container": container, "lines": 100}, "Read container logs", "Show the tail of the container log.")
            )
        if container and any(verb in lowered for verb in ("start", "stop", "restart")):
            verb = "restart" if "restart" in lowered else ("start" if "start" in lowered else "stop")
            steps.append(
                self._add(
                    "containers",
                    verb,
                    {"container": container},
                    f"{verb.capitalize()} container",
                    f"{verb.capitalize()} the container. This changes runtime state and requires approval.",
                    risk=RiskLevel.HIGH,
                    expected_changes=f"The container '{container}' will be {verb}ed.",
                    optional=False,
                )
            )
        steps.append(
            PlanStep(
                index=0,
                title="Summarize container state",
                description="Explain the runtime and container state in plain language.",
            )
        )
        return steps

    def _file_steps(self, intent: Intent) -> list[PlanStep]:
        lowered = intent.raw_text.lower()
        paths = intent.entities.get("paths") or []
        target = paths[0] if paths else "~"
        steps = [self._add("files", "disk_usage", {}, "Show filesystem usage", "Display mounted filesystems and free space.")]
        if any(term in lowered for term in ("large", "big", "space", "du ")):
            steps.append(
                self._add(
                    "python3",
                    "find_large_files",
                    {"directory": target, "threshold_mb": 100, "limit": 20},
                    "Find large files",
                    "Scan the directory and report the largest files without modifying anything.",
                )
            )
        if any(term in lowered for term in ("list", "show", "ls", "contents")):
            steps.append(
                self._add("files", "list", {"path": target, "all": True}, "List directory contents", "Show entries in the requested directory.")
            )
        if any(term in lowered for term in ("permission", "chmod", "owner", "chown")):
            steps.append(
                self._add("files", "stat", {"path": target}, "Inspect permissions", "Show ownership and mode bits.")
            )
        if any(term in lowered for term in ("delete", "remove", "rm ")):
            steps.append(
                self._add(
                    "files",
                    "remove",
                    {"path": target, "recursive": True},
                    "Remove path",
                    "Remove the requested path. This is destructive and requires explicit approval.",
                    risk=RiskLevel.HIGH,
                    expected_changes=f"Deletes '{target}'.",
                    optional=False,
                )
            )
        steps.append(
            PlanStep(
                index=0,
                title="Summarize findings",
                description="Summarise the storage findings and highlight anything unusually large.",
            )
        )
        return steps

    def _development_steps(self, intent: Intent) -> list[PlanStep]:
        lowered = intent.raw_text.lower()
        steps = [
            self._add("python3", "version", {}, "Check Python", "Show the active Python interpreter version."),
            self._add("python3", "pip_check", {}, "Check dependency consistency", "Run pip's dependency consistency check."),
        ]
        paths = intent.entities.get("paths") or []
        target = paths[0] if paths else "."
        if any(term in lowered for term in ("virtualenv", "venv", "environment")):
            steps.append(
                self._add(
                    "python3",
                    "venv_create",
                    {"path": f"{target}/.venv"},
                    "Create virtual environment",
                    "Create an isolated Python environment inside the project.",
                    risk=RiskLevel.MEDIUM,
                    expected_changes=f"Creates a virtual environment at {target}/.venv.",
                    optional=False,
                )
            )
        if any(term in lowered for term in ("test", "pytest", "run")):
            steps.append(
                self._add(
                    "python3",
                    "run_tests",
                    {"path": target},
                    "Run tests",
                    "Execute the project's test suite. This executes project code and requires approval.",
                    risk=RiskLevel.MEDIUM,
                    expected_changes="Runs the configured test command in the project directory.",
                    optional=False,
                )
            )
        if any(term in lowered for term in ("compile", "syntax", "check code")):
            steps.append(
                self._add(
                    "python3",
                    "compile",
                    {"path": target},
                    "Compile-check sources",
                    "Run a Python syntax/bytecode compilation check.",
                )
            )
        if any(term in lowered for term in ("edit", "patch", "fix", "apply", "modify")):
            steps.append(
                self._add(
                    "python3",
                    "apply_patch",
                    {"project": target, "operations": []},
                    "Apply proposed patch",
                    "Apply an explicitly reviewed patch. The exact diff must be supplied before approval.",
                    risk=RiskLevel.MEDIUM,
                    expected_changes="Applies the reviewed unified changes described in the approval request.",
                    optional=False,
                )
            )
        if any(term in lowered for term in ("git", "repository", "commit")):
            steps.append(self._add("git", "status", {"path": target}, "Inspect repository state", "Show working tree status."))
        steps.append(
            PlanStep(
                index=0,
                title="Summarize diagnosis",
                description="Explain the likely cause and the smallest safe next step.",
            )
        )
        return steps

    def _log_steps(self, intent: Intent) -> list[PlanStep]:
        lowered = intent.raw_text.lower()
        paths = intent.entities.get("paths") or []
        steps = [self._add("services", "recent", {"lines": 200}, "Read recent journal entries", "Show recent system journal entries without pager noise.")]
        if paths:
            target = paths[0]
            steps.append(self._add("files", "tail", {"path": target, "lines": 200}, "Read log tail", "Show the last lines of the requested log file."))
            if any(term in lowered for term in ("error", "fail", "exception", "warn")):
                steps.append(
                    self._add(
                        "files",
                        "grep",
                        {"path": target, "pattern": "error|failed|exception|warning", "ignore_case": True},
                        "Search for error lines",
                        "Filter the log for error and warning signatures.",
                    )
                )
        steps.append(
            PlanStep(
                index=0,
                title="Explain the failure",
                description="Explain the likely cause and propose a bounded next diagnostic step.",
            )
        )
        return steps

    def _security_steps(self, intent: Intent) -> list[PlanStep]:
        lowered = intent.raw_text.lower()
        steps = []
        if self.registry.available("ufw"):
            steps.append(self._add("security", "ufw_status", {}, "Inspect firewall status", "Show the configured firewall state."))
        if self.registry.available("nft"):
            steps.append(self._add("security", "nft_list", {}, "List firewall rules", "Read the active nftables ruleset."))
        if self.registry.available("ss"):
            steps.append(self._add("network", "listening", {}, "List listening services", "Show locally listening sockets."))
        steps.append(self._add("security", "identity", {}, "Show current identity", "Display the current user and group context."))
        if any(verb in lowered for verb in ("enable", "disable", "add", "remove", "change")):
            steps.append(
                PlanStep(
                    index=0,
                    title="Propose firewall change",
                    description="A firewall change is potentially disruptive; the plan will only propose it after diagnostics and explicit approval.",
                    risk=RiskLevel.HIGH,
                    requires_approval=True,
                )
            )
        return steps

    # ------------------------------------------------------------------
    # Summaries and memory
    # ------------------------------------------------------------------

    def _summarize(self, intent: Intent, steps: Sequence[PlanStep]) -> str:
        count = len(steps)
        if intent.requires_clarification:
            return "Clarifying question required; only safe read-only diagnostics are proposed."
        actions = ", ".join(step.title for step in steps[:4])
        suffix = f" and {count - 4} more step(s)" if count > 4 else ""
        return f"Plan for: {intent.objective}\nSteps: {actions}{suffix}."

    def _memory_hints(self, intent: Intent) -> list[str]:
        if self.memory_retriever is None:
            return []
        try:
            records = self.memory_retriever.search(intent.objective, limit=3)
        except Exception:
            return []
        return [f"Prior verified solution ({record.memory_id}): {record.title}" for record in records[:3]]


def re_search(text: str, pattern: str) -> bool:
    import re

    return bool(re.search(pattern, text))
