"""KaliMind AI command-line interface."""

from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

from kalimind.banner import collect_banner_info, render_banner
from kalimind.config.loader import ConfigError, load_config, save_config, set_key, validate
from kalimind.core.agent import Agent, build_agent
from kalimind.core.task_manager import TaskStore
from kalimind.inference.model_manager import LocalModelRuntime, ModelManager, save_benchmark
from kalimind.memory.database import MemoryDatabase
from kalimind.memory.feedback import FeedbackStore
from kalimind.memory.learning import LearningEngine
from kalimind.memory.retrieval import MemoryRetriever
from kalimind.security.audit import AuditLogger
from kalimind.security.permissions import require_non_root
from kalimind.security.policy import ExecutionMode
from kalimind.system.diagnostics import overall_status, run_diagnostics
from kalimind.system.hardware import SystemInfo, collect, is_supported_kali
from kalimind.system.network import NetworkInspector, NetworkReport
from kalimind.system.updater import check_for_update, install_release
from kalimind.tools.bootstrap import build_default_registry
from kalimind.utils.logging import configure_logging, get_logger
from kalimind.utils.paths import (
    audit_file,
    config_file,
    database_file,
    ensure_runtime_dirs,
    state_dir,
)

LOGGER = get_logger("cli")

VERSION = "0.3.0"


@dataclass
class Runtime:
    config: Dict[str, Any]
    console: Any
    registry: Any
    memory: Optional[MemoryDatabase]
    retriever: Optional[MemoryRetriever]
    learning: Optional[LearningEngine]
    feedback: Optional[FeedbackStore]
    task_store: Any
    audit: Optional[AuditLogger]
    models: ModelManager
    model_runtime: LocalModelRuntime
    agent: Agent
    approval: Any
    system_info: SystemInfo
    network_report: NetworkReport
    discovery_count: int
    session_id: str = ""


def _ensure_dirs() -> None:
    try:
        ensure_runtime_dirs()
    except OSError:
        pass


def build_runtime(args: argparse.Namespace) -> Runtime:
    _ensure_dirs()
    config = load_config(args.config)
    if args.mode:
        config = dict(config)
        config.setdefault("execution", {})["mode"] = args.mode.lower()
    if args.model:
        config = dict(config)
        config.setdefault("inference", {})["model"] = args.model

    console = _console_for(config, args)
    registry = build_default_registry(config)
    discovered = [tool for tool in registry.list_tools() if tool.discovered]
    discovery_count = len(discovered)

    memory: Optional[MemoryDatabase] = None
    retriever: Optional[MemoryRetriever] = None
    learning: Optional[LearningEngine] = None
    feedback: Optional[FeedbackStore] = None
    try:
        memory_path = config.get("paths", {}).get("database") or str(database_file())
        memory = MemoryDatabase(memory_path)
        retriever = MemoryRetriever(memory)
        learning = LearningEngine(memory, store_failures=bool(config.get("memory", {}).get("store_failures", True)))
        feedback = FeedbackStore(memory)
    except Exception as exc:
        LOGGER.warning("Local memory unavailable: %s", exc)
        memory = None
        retriever = None
        learning = None
        feedback = None

    try:
        task_store = TaskStore(state_dir() / "tasks.db")
    except Exception as exc:
        LOGGER.warning("Task history unavailable: %s", exc)
        task_store = None

    audit: Optional[AuditLogger] = None
    if config.get("security", {}).get("audit_log", True):
        try:
            audit = AuditLogger(audit_file())
        except Exception as exc:
            LOGGER.debug("Audit logging unavailable: %s", exc)

    models = ModelManager(config)
    model_runtime = models.runtime()
    approval = _approval_for(config, console, args)
    agent = build_agent(
        config,
        registry,
        runtime=model_runtime,
        memory=memory,
        retriever=retriever,
        learning=learning,
        task_store=task_store,
        audit=audit,
    )
    system_info = collect()
    try:
        network_report = NetworkInspector().inspect()
    except Exception:
        network_report = NetworkReport(hostname=socket.gethostname())
    return Runtime(
        config=config,
        console=console,
        registry=registry,
        memory=memory,
        retriever=retriever,
        learning=learning,
        feedback=feedback,
        task_store=task_store,
        audit=audit,
        models=models,
        model_runtime=model_runtime,
        agent=agent,
        approval=approval,
        system_info=system_info,
        network_report=network_report,
        discovery_count=discovery_count,
        session_id="cli-" + uuid.uuid4().hex[:8],
    )


def _console_for(config: Dict[str, Any], args: argparse.Namespace) -> Any:
    from kalimind.ui.console import Console
    from kalimind.ui.themes import get_theme

    theme_name = getattr(args, "theme", None) or config.get("ui", {}).get("theme", "kali-dark")
    color_mode = config.get("ui", {}).get("color_mode", "auto")
    return Console(theme=get_theme(theme_name), color_mode=color_mode)


def _approval_for(config: Dict[str, Any], console: Any, args: argparse.Namespace) -> Any:
    from kalimind.ui.console import ApprovalConsole

    return ApprovalConsole(console, assume_yes=bool(getattr(args, "yes", False)), allow_high=bool(getattr(args, "allow_high", False)))


def _print_banner(runtime: Runtime, args: argparse.Namespace) -> None:
    if getattr(args, "json", False) or getattr(args, "no_banner", False):
        return
    if not runtime.config.get("ui", {}).get("show_banner", True):
        return
    try:
        info = collect_banner_info(
            version=VERSION,
            model=runtime.config.get("inference", {}).get("model"),
            mode=runtime.config.get("execution", {}).get("mode", "interactive"),
            console=runtime.console,
            system_info=runtime.system_info,
        )
        render = render_banner(info, console=runtime.console, color=runtime.console.color)
        print(render)
        print()
    except Exception as exc:
        LOGGER.debug("Banner rendering failed: %s", exc)


# ----------------------------------------------------------------------
# Parsing
# ----------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="kalimind",
        description="KaliMind AI - local autonomous terminal intelligence for Kali Linux.",
        epilog="Only Kali Linux is supported. Commands never bypass the deterministic security policy.",
    )
    parser.add_argument("--version", action="version", version=f"KaliMind AI {VERSION}")
    parser.add_argument("--config", help="Path to a YAML or JSON configuration file.")
    parser.add_argument("--no-banner", action="store_true", help="Suppress the startup banner.")
    parser.add_argument("--json", action="store_true", help="Emit machine-readable JSON output.")
    parser.add_argument("--mode", choices=[item.value for item in ExecutionMode], help="Override the execution mode.")
    parser.add_argument("--model", help="Override the active model name.")
    parser.add_argument("--theme", choices=sorted(__import__("kalimind.ui.themes", fromlist=["THEMES"]).THEMES), help="Terminal colour theme.")
    parser.add_argument("--yes", action="store_true", help="Approve LOW and MEDIUM operations without prompting.")
    parser.add_argument("--allow-high", action="store_true", help="Also approve HIGH-risk operations when --yes is used.")
    parser.add_argument("--dry-run", action="store_true", help="Show what would run without executing it.")
    parser.add_argument("--debug", action="store_true", help="Enable verbose diagnostics.")
    parser.add_argument("-v", "--verbose", action="count", default=0, help="Increase verbosity.")

    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    sub.add_parser("version", help="Show version information.")
    sub.add_parser("help", help="Show detailed command help.")
    sub.add_parser("tui", help="Launch the Textual terminal interface (optional dependency).")

    chat = sub.add_parser("chat", help="Start an interactive conversation.")
    chat.add_argument("--mode", choices=[item.value for item in ExecutionMode])
    chat.add_argument("--yes", action="store_true")
    chat.add_argument("--allow-high", action="store_true")
    chat.add_argument("--dry-run", action="store_true")

    ask = sub.add_parser("ask", help="Ask a question or request an explanation.")
    ask.add_argument("question", help="Natural-language question.")
    ask.add_argument("--mode", choices=[item.value for item in ExecutionMode])
    ask.add_argument("--stream", action="store_true", help="Stream local model output as it arrives.")

    plan = sub.add_parser("plan", help="Show the proposed workflow without executing it.")
    plan.add_argument("task", help="Natural-language task description.")
    plan.add_argument("--mode", choices=[item.value for item in ExecutionMode])

    run = sub.add_parser("run", help="Plan and execute a task with approval gates.")
    run.add_argument("task", help="Natural-language task description.")
    run.add_argument("--mode", choices=[item.value for item in ExecutionMode])
    run.add_argument("--yes", action="store_true")
    run.add_argument("--allow-high", action="store_true")
    run.add_argument("--dry-run", action="store_true")

    update = sub.add_parser("update", help="Check for a newer release and install it.")
    update.add_argument("--check", action="store_true", help="Only report whether a newer release exists.")
    update.add_argument("--json", action="store_true", dest="json_output", help="Emit machine-readable JSON.")
    update.add_argument("--yes", action="store_true", default=argparse.SUPPRESS, help="Install without prompting.")

    status = sub.add_parser("status", help="Show system, model and registry status.")
    status.add_argument("--json", action="store_true", dest="json_output")

    sub.add_parser("doctor", help="Run local diagnostic checks.")

    benchmark = sub.add_parser("benchmark", help="Benchmark the selected local model or a synthetic CPU workload.")
    benchmark.add_argument("--model", help="Model to benchmark.")
    benchmark.add_argument("--json", action="store_true", dest="json_output")

    tools = sub.add_parser("tools", help="Inspect the local tool registry.")
    tools.add_argument("--json", action="store_true", dest="json_output")
    tools_sub = tools.add_subparsers(dest="tools_command")
    tools_list = tools_sub.add_parser("list", help="List registered tools.")
    tools_list.add_argument("--category", help="Filter by category.")
    tools_list.add_argument("--installed", action="store_true", help="Only tools that are currently installed.")
    tools_search = tools_sub.add_parser("search", help="Search tools by name or description.")
    tools_search.add_argument("query")
    tools_info = tools_sub.add_parser("info", help="Show tool actions and documentation.")
    tools_info.add_argument("tool")
    tools_sub.add_parser("refresh", help="Rescan PATH and package metadata.")

    models = sub.add_parser("models", help="Inspect and manage local models.")
    models.add_argument("--json", action="store_true", dest="json_output")
    models_sub = models.add_subparsers(dest="models_command")
    models_sub.add_parser("list", help="List discovered models.")
    models_select = models_sub.add_parser(
        "select",
        help="Select a model for future sessions (prompts when MODEL is omitted).",
    )
    models_select.add_argument("model", nargs="?", help="Model name; omit to choose interactively from discovered models.")
    models_info = models_sub.add_parser("info", help="Show model metadata.")
    models_info.add_argument("model")
    models_bench = models_sub.add_parser("benchmark", help="Benchmark a model.")
    models_bench.add_argument("model")
    models_bench.add_argument("--json", action="store_true", dest="json_output")

    memory = sub.add_parser("memory", help="Manage persistent local memory.")
    memory.add_argument("--json", action="store_true", dest="json_output")
    memory_sub = memory.add_subparsers(dest="memory_command")
    memory_list = memory_sub.add_parser("list", help="List stored memories.")
    memory_list.add_argument("--limit", type=int, default=20)
    memory_search = memory_sub.add_parser("search", help="Search stored memories.")
    memory_search.add_argument("query")
    memory_search.add_argument("--limit", type=int, default=10)
    memory_export = memory_sub.add_parser("export", help="Export memories to a JSON file.")
    memory_export.add_argument("destination")
    memory_delete = memory_sub.add_parser("delete", help="Delete one memory by id.")
    memory_delete.add_argument("memory_id", type=str)
    memory_sub.add_parser("clear", help="Delete all memories (asks for confirmation).")
    memory_sub.add_parser("stats", help="Show memory statistics.")

    history = sub.add_parser("history", help="Show recent task history.")
    history.add_argument("--limit", type=int, default=20)
    history.add_argument("--json", action="store_true", dest="json_output")

    audit = sub.add_parser("audit", help="Show recent audit-log entries.")
    audit.add_argument("--limit", type=int, default=20)
    audit.add_argument("--json", action="store_true", dest="json_output")

    config_cmd = sub.add_parser("config", help="Inspect or modify configuration.")
    config_sub = config_cmd.add_subparsers(dest="config_command")
    config_sub.add_parser("show", help="Show the effective configuration.")
    config_sub.add_parser("path", help="Show the configuration file path.")
    config_set = config_sub.add_parser("set", help="Set one configuration value (JSON scalar).")
    config_set.add_argument("key")
    config_set.add_argument("value")

    return parser


# ----------------------------------------------------------------------
# Command implementations
# ----------------------------------------------------------------------


def cmd_version(args: argparse.Namespace, runtime: Runtime) -> int:
    payload = {
        "name": "KaliMind AI",
        "version": VERSION,
        "build": "2026-12-13",
        "author": "Dinesh Pathro",
        "repository": "https://github.com/mrdineshpathro/KaliMind-AI",
        "python": sys.version.split()[0],
        "platform": sys.platform,
    }
    if getattr(args, "json", False):
        _emit_json(payload)
    else:
        for key, value in payload.items():
            print(f"{key + ':':<12}{value}")
    return 0


def cmd_update(args: argparse.Namespace, runtime: Runtime) -> int:
    info = check_for_update()
    if getattr(args, "json_output", False) or getattr(args, "json", False):
        payload = info.to_dict()
        payload["updated"] = False
        if info.error:
            _emit_json(payload)
            return 1
        if not info.available or getattr(args, "check", False):
            _emit_json(payload)
            return 0
        if not getattr(args, "yes", False):
            payload["message"] = "Update available; rerun with --yes to install."
            _emit_json(payload)
            return 0
        ok, message = install_release(info.latest_version, tag=info.release_tag)
        payload["updated"] = ok
        payload["message"] = message
        _emit_json(payload)
        return 0 if ok else 1

    if info.error:
        print(runtime.console.error(info.error))
        return 1
    if not info.available:
        print(runtime.console.success(f"KaliMind AI is up to date (v{info.current_version})."))
        return 0

    print(runtime.console.info(f"KaliMind AI v{info.latest_version} is available (current v{info.current_version})."))
    if info.published_at:
        print(runtime.console.muted(f"Released: {info.published_at}"))
    for line in info.notes.splitlines()[:8]:
        print(runtime.console.muted(line))
    if getattr(args, "check", False):
        print(runtime.console.info(f"Release notes: {info.release_url}"))
        return 0
    if not getattr(args, "yes", False):
        if not runtime.console.ask_yes_no("Update now?"):
            print(runtime.console.info("Update cancelled; configuration unchanged."))
            return 0

    ok, message = install_release(info.latest_version, tag=info.release_tag)
    if ok:
        print(runtime.console.success(message))
        return 0
    print(runtime.console.error(message))
    return 1


def cmd_status(args: argparse.Namespace, runtime: Runtime) -> int:
    info = runtime.system_info
    model = runtime.config.get("inference", {}).get("model")
    online = runtime.network_report.default_gateway != ""
    tasks = runtime.task_store.list_tasks(limit=1) if runtime.task_store is not None else []
    payload = {
        "version": VERSION,
        "operating_system": info.os.pretty_name or info.os.name,
        "kernel": info.os.kernel,
        "architecture": info.os.architecture,
        "kali_linux": info.os.is_kali,
        "hostname": info.hostname,
        "cpu": info.cpu.model,
        "cpu_cores": info.cpu.cores,
        "ram_gb": round(info.memory.total_bytes / (1024 ** 3), 2),
        "gpu": info.gpu.to_dict(),
        "model": model,
        "execution_mode": runtime.config.get("execution", {}).get("mode", "interactive"),
        "internet": "reachable" if online else "offline or local-only",
        "memory_database": "available" if runtime.memory is not None else "unavailable",
        "tool_registry": len(runtime.registry),
        "documentation_only_tools": runtime.discovery_count,
        "task_history_entries": len(tasks),
    }
    if getattr(args, "json", False) or getattr(args, "json_output", False):
        _emit_json(payload)
        return 0
    runtime.console.rule("KaliMind AI status")
    runtime.console.table(
        ["Area", "Value"],
        [
            ["Operating system", payload["operating_system"]],
            ["Kernel", payload["kernel"]],
            ["CPU", f"{payload['cpu']} ({payload['cpu_cores']} cores)"],
            ["RAM", f"{payload['ram_gb']} GiB"],
            ["GPU", info.gpu.name if info.gpu.present else "none detected"],
            ["Active model", model or "none selected"],
            ["Execution mode", payload["execution_mode"]],
            ["Internet", payload["internet"]],
            ["Memory database", payload["memory_database"]],
            ["Tool registry", f"{payload['tool_registry']} tools ({payload['documentation_only_tools']} documentation-only)"],
            ["Task history", f"{payload['task_history_entries']} recent task(s)"],
        ],
        title="System overview",
    )
    return 0


def cmd_doctor(args: argparse.Namespace, runtime: Runtime) -> int:
    checks = run_diagnostics()
    if getattr(args, "json", False):
        _emit_json(
            {
                "overall": overall_status(checks),
                "checks": [check.to_dict() for check in checks],
            }
        )
        return 0
    runtime.console.rule("KaliMind AI diagnostics")
    runtime.console.table(
        ["Check", "Status", "Detail"],
        [[check.name, check.status.upper(), check.detail] for check in checks],
    )
    runtime.console.status_line(overall_status(checks), "Overall diagnostic status")
    return 0


def cmd_benchmark(args: argparse.Namespace, runtime: Runtime) -> int:
    model = args.model or runtime.config.get("inference", {}).get("model")
    try:
        benchmark = runtime.models.benchmark(model or "")
    except Exception as exc:
        payload = {
            "model": model,
            "note": "Model benchmark unavailable; running a synthetic CPU micro-benchmark instead.",
            "error": str(exc),
        }
        if getattr(args, "json", False):
            _emit_json(payload)
            return 0
        runtime.console.warning(f"Model benchmark unavailable: {exc}")
        runtime.console.info("Running a synthetic CPU micro-benchmark (not model performance).")
        started = time.monotonic()
        total = 0
        for index in range(200_000):
            total += index % 17
        elapsed = time.monotonic() - started
        payload.update(
            {
                "synthetic_benchmark": True,
                "iterations": 200_000,
                "elapsed_seconds": round(elapsed, 4),
                "checksum": total,
            }
        )
        _emit_json(payload)
        return 0
    benchmark.model = benchmark.model or model or "unknown"
    path = save_benchmark(benchmark)
    payload = benchmark.to_dict()
    payload["history_file"] = str(path)
    payload["note"] = "Measured locally; results depend on hardware, model and load."
    if getattr(args, "json", False):
        _emit_json(payload)
        return 0
    runtime.console.table(
        ["Property", "Value"],
        [
            ["Model", benchmark.model],
            ["Backend", benchmark.backend],
            ["Elapsed", f"{benchmark.elapsed_seconds:.3f} s"],
            ["Output tokens", benchmark.output_tokens],
            ["Tokens/second", benchmark.tokens_per_second if benchmark.tokens_per_second is not None else "n/a"],
        ],
    )
    return 0


def cmd_tools(args: argparse.Namespace, runtime: Runtime) -> int:
    command = getattr(args, "tools_command", None)
    if command == "list":
        tools = runtime.registry.list_tools(category=getattr(args, "category", None), installed_only=bool(getattr(args, "installed", False)))
        if getattr(args, "json", False) or getattr(args, "json_output", False):
            _emit_json([tool_to_dict(tool) for tool in tools])
            return 0
        runtime.console.table(
            ["Tool", "Category", "Status", "Version"],
            [
                [
                    tool.name,
                    tool.category,
                    "adapter" if tool.adapter is not None else "documentation-only",
                    tool.version or "-",
                ]
                for tool in tools
            ],
        )
        return 0
    if command == "search":
        query = getattr(args, "query", "")
        matches = runtime.registry.search(query)
        if getattr(args, "json", False) or getattr(args, "json_output", False):
            _emit_json([tool_to_dict(tool) for tool in matches])
            return 0
        runtime.console.table(
            ["Tool", "Category", "Description"],
            [[tool.name, tool.category, tool.description] for tool in matches],
        )
        return 0
    if command == "info":
        tool = runtime.registry.get(getattr(args, "tool", ""))
        if tool is None:
            runtime.console.error(f"Unknown tool: {getattr(args, 'tool', '')}")
            return 1
        actions = tool.actions()
        if getattr(args, "json", False) or getattr(args, "json_output", False):
            _emit_json(
                {
                    "name": tool.name,
                    "category": tool.category,
                    "executable": tool.executable,
                    "description": tool.description,
                    "actions": {
                        name: {
                            "description": spec.description,
                            "risk": spec.risk.value,
                            "requires_sudo": spec.requires_sudo,
                            "arguments": {
                                key: {"type": value.type, "required": value.required, "description": value.description}
                                for key, value in spec.arguments.items()
                            },
                        }
                        for name, spec in actions.items()
                    },
                    "documentation": runtime.registry.documentation(tool.name),
                }
            )
            return 0
        runtime.console.table(["Action", "Risk", "Requires sudo", "Description"], [[name, spec.risk.value, "yes" if spec.requires_sudo else "no", spec.description] for name, spec in actions.items()])
        if runtime.registry.documentation(tool.name):
            print(runtime.console.muted(runtime.registry.documentation(tool.name)))
        return 0
    if command == "refresh":
        before = len(runtime.registry)
        registry = build_default_registry(runtime.config, discover=True)
        runtime.registry = registry
        runtime.discovery_count = sum(1 for tool in registry.list_tools() if tool.discovered)
        runtime.agent = build_agent(
            runtime.config,
            registry,
            runtime=runtime.model_runtime,
            memory=runtime.memory,
            retriever=runtime.retriever,
            learning=runtime.learning,
            task_store=runtime.task_store,
            audit=runtime.audit,
        )
        if getattr(args, "json", False) or getattr(args, "json_output", False):
            _emit_json({"registered_tools": len(runtime.registry), "before": before})
            return 0
        runtime.console.success(f"Registry refreshed: {before} -> {len(runtime.registry)} entries")
        return 0
    runtime.console.error("Use: kalimind tools list|search|info|refresh")
    return 2


def tool_to_dict(tool: Any) -> Dict[str, Any]:
    return {
        "name": tool.name,
        "category": tool.category,
        "description": tool.description,
        "executable": tool.executable,
        "version": tool.version,
        "adapter": tool.adapter is not None,
        "actions": sorted(tool.actions()),
        "documentation": tool.documentation_source,
    }


def _model_choice_labels(models: Sequence[Any]) -> List[str]:
    """Build readable labels for the interactive model picker."""
    labels: List[str] = []
    for model in models:
        details = []
        if model.quantization:
            details.append(model.quantization)
        if model.size_gb is not None:
            details.append(f"{model.size_gb:.2f} GiB")
        if model.backend:
            details.append(model.backend)
        labels.append(f"{model.name} ({', '.join(details)})" if details else model.name)
    return labels


def cmd_models(args: argparse.Namespace, runtime: Runtime) -> int:
    command = getattr(args, "models_command", None)
    if command == "list":
        models = runtime.models.discover()
        selected = runtime.config.get("inference", {}).get("model")
        if getattr(args, "json", False) or getattr(args, "json_output", False):
            _emit_json(
                {
                    "selected": selected,
                    "models": [model.to_dict() for model in models],
                }
            )
            return 0
        if not models:
            print(runtime.console.warning("No local models discovered. Install a model with your backend (for example `ollama pull qwen2.5-coder:3b`)."))
            return 0
        runtime.console.table(
            ["Model", "Backend", "Size", "Family", "Quant", "Selected"],
            [
                [
                    model.name,
                    model.backend,
                    f"{model.size_gb:.2f} GiB" if model.size_gb is not None else "-",
                    model.family or "-",
                    model.quantization or "-",
                    "yes" if model.name == selected else "",
                ]
                for model in models
            ],
        )
        return 0
    if command == "select":
        requested = (getattr(args, "model", "") or "").strip()
        models = runtime.models.discover()
        if requested:
            if not models:
                print(runtime.console.error("No local models discovered."))
                return 1
            model = requested
        else:
            runnable = [item for item in models if item.runnable]
            if not runnable:
                print(
                    runtime.console.error(
                        "No runnable local models discovered. GGUF files remain documentation-only "
                        "until a server or reviewed loader is configured."
                    )
                )
                return 1
            index = runtime.console.ask_choice(
                "Which model should be used?",
                _model_choice_labels(runnable),
                required=True,
            )
            if index is None:
                print(runtime.console.error("No model selected; configuration unchanged."))
                return 1
            model = runnable[index].name
        if runtime.models.switch_model(model):
            print(runtime.console.success(f"Selected '{model}'. New sessions will use it; current session unchanged."))
            return 0
        print(runtime.console.error("Could not persist the model selection."))
        return 1
    if command == "info":
        model = getattr(args, "model", "")
        payload = {"model": model}
        for backend in runtime.models.backends:
            if backend.is_available():
                try:
                    payload.update({f"{backend.name}.info": backend.model_info(model)})
                except Exception as exc:
                    payload[f"{backend.name}.error"] = str(exc)
        if getattr(args, "json", False) or getattr(args, "json_output", False):
            _emit_json(payload)
        else:
            runtime.console.table(["Property", "Value"], [[key, str(value)] for key, value in payload.items()])
        return 0
    if command == "benchmark":
        model = getattr(args, "model", "")
        try:
            benchmark = runtime.models.benchmark(model)
            save_benchmark(benchmark)
            if getattr(args, "json", False) or getattr(args, "json_output", False):
                _emit_json(benchmark.to_dict())
            else:
                runtime.console.success(f"{benchmark.model}: {benchmark.tokens_per_second} tokens/s ({benchmark.elapsed_seconds:.2f}s)")
            return 0
        except Exception as exc:
            runtime.console.error(f"Benchmark failed: {exc}")
            return 1
    runtime.console.error("Use: kalimind models list|select|info|benchmark")
    return 2


def cmd_memory(args: argparse.Namespace, runtime: Runtime) -> int:
    if runtime.memory is None or runtime.retriever is None:
        runtime.console.error("Local memory is unavailable in this environment.")
        return 1
    command = getattr(args, "memory_command", None)
    if command == "list":
        limit = getattr(args, "limit", 20)
        records = runtime.memory.list_memories(limit=limit)
        if getattr(args, "json", False) or getattr(args, "json_output", False):
            _emit_json([record.to_dict() for record in records])
            return 0
        runtime.console.table(
            ["ID", "Category", "Confidence", "Title"],
            [[record.memory_id, record.category, f"{record.confidence:.2f}", record.title] for record in records],
        )
        return 0
    if command == "search":
        query = getattr(args, "query", "")
        records = runtime.retriever.search(query, limit=getattr(args, "limit", 10))
        if getattr(args, "json", False) or getattr(args, "json_output", False):
            _emit_json([record.to_dict() for record in records])
            return 0
        if not records:
            runtime.console.info("No matching memories.")
            return 0
        print(runtime.retriever.context_for(query))
        return 0
    if command == "export":
        destination = Path(getattr(args, "destination", "kalimind-memory.json"))
        target = runtime.memory.export_json(destination)
        runtime.console.success(f"Exported {runtime.memory.count()} memory entries to {target}")
        return 0
    if command == "delete":
        raw_id = str(getattr(args, "memory_id", "")).strip()
        if raw_id.startswith("mem-"):
            raw_id = raw_id[4:]
        try:
            memory_id = int(raw_id)
        except ValueError:
            runtime.console.error("Memory id must be numeric or a mem-... identifier.")
            return 2
        if runtime.memory.delete_memory(memory_id):
            runtime.console.success(f"Deleted memory {memory_id}.")
            return 0
        runtime.console.error(f"Memory {memory_id} not found.")
        return 1
    if command == "clear":
        if not runtime.console.ask_yes_no("Delete all stored memories? This cannot be undone.", default=False):
            runtime.console.info("Memory left unchanged.")
            return 0
        runtime.memory.clear()
        runtime.console.success("All memories deleted.")
        return 0
    if command == "stats":
        records = runtime.memory.list_memories(limit=100_000)
        categories: dict[str, int] = {}
        for record in records:
            categories[record.category] = categories.get(record.category, 0) + 1
        payload = {
            "total": len(records),
            "categories": categories,
            "feedback_entries": _feedback_count(runtime),
        }
        if getattr(args, "json", False) or getattr(args, "json_output", False):
            _emit_json(payload)
            return 0
        runtime.console.table(["Category", "Entries"], sorted(categories.items(), key=lambda item: -item[1]))
        return 0
    runtime.console.error("Use: kalimind memory list|search|export|delete|clear|stats")
    return 2


def _feedback_count(runtime: Runtime) -> int:
    if runtime.feedback is None:
        return 0
    try:
        return len(runtime.feedback.recent(limit=100_000))
    except Exception:
        return 0


def cmd_history(args: argparse.Namespace, runtime: Runtime) -> int:
    limit = getattr(args, "limit", 20)
    tasks = runtime.task_store.list_tasks(limit=limit) if runtime.task_store is not None else []
    if getattr(args, "json", False) or getattr(args, "json_output", False):
        _emit_json(
            [
                {
                    "task_id": task.id,
                    "objective": task.objective,
                    "status": task.status,
                    "mode": task.mode,
                    "updated_at": task.updated_at,
                    "summary": task.summary,
                    "steps": [step.to_dict() for step in task.steps],
                }
                for task in tasks
            ]
        )
        return 0
    if not tasks:
        runtime.console.info("No tasks recorded yet.")
        return 0
    runtime.console.table(
        ["Task", "Status", "Objective", "Updated"],
        [[task.id, task.status, task.objective[:70], task.updated_at] for task in tasks],
    )
    return 0


def cmd_audit(args: argparse.Namespace, runtime: Runtime) -> int:
    limit = getattr(args, "limit", 20)
    entries = runtime.audit.tail(limit) if runtime.audit is not None else []
    if getattr(args, "json", False) or getattr(args, "json_output", False):
        _emit_json(entries)
        return 0
    if not entries:
        runtime.console.info("No audit entries recorded.")
        return 0
    for entry in entries:
        timestamp = entry.get("timestamp", "")
        event = entry.get("event", "")
        details = {key: value for key, value in entry.items() if key not in {"timestamp", "event", "pid"}}
        runtime.console.line(f"{runtime.console.muted(timestamp)} {runtime.console.bold(event)} {runtime.console.muted(json.dumps(details, default=str)[:220])}")
    return 0


def cmd_config(args: argparse.Namespace, runtime: Runtime) -> int:
    command = getattr(args, "config_command", None)
    if command == "path":
        print(config_file())
        return 0
    if command == "show":
        _emit_json(runtime.config)
        return 0
    if command == "set":
        key = getattr(args, "key", "")
        raw_value = getattr(args, "value", "")
        try:
            value = json.loads(raw_value)
        except ValueError:
            value = raw_value
        updated = set_key(runtime.config, key, value)
        problems = validate(updated)
        if problems:
            runtime.console.error("Invalid value: " + "; ".join(problems))
            return 1
        target = save_config(updated)
        runtime.console.success(f"Set {key} = {value!r} in {target}")
        return 0
    runtime.console.error("Use: kalimind config show|path|set")
    return 2


def cmd_tui(args: argparse.Namespace, runtime: Runtime) -> int:
    try:
        from kalimind.ui.tui import run_tui

        run_tui(runtime)
        return 0
    except Exception as exc:
        runtime.console.error(f"Terminal interface unavailable: {exc}")
        return 1


# ----------------------------------------------------------------------
# Interactive chat
# ----------------------------------------------------------------------


def _handle_slash(runtime: Runtime, line: str, state: Dict[str, Any]) -> Optional[bool]:
    """Handle a slash command; return False to exit, None to continue."""

    parts = line.strip().split(maxsplit=1)
    command = parts[0].lower()
    argument = parts[1].strip() if len(parts) > 1 else ""
    console = runtime.console
    if command in {"/exit", "/quit", "/q"}:
        return False
    if command == "/help":
        console.rule("Slash commands")
        for item in [
            "/help", "/clear", "/exit", "/status", "/model [name]", "/models", "/memory",
            "/tools", "/history", "/config", "/mode <mode>", "/plan", "/stop", "/debug", "/doctor", "/audit",
        ]:
            print("  " + item)
        console.muted("Natural-language requests are handled by KaliMind; state-changing steps always ask for approval.")
        return None
    if command == "/clear":
        if os.name != "nt" and console.color:
            print("\033[2J\033[H", end="")
        else:
            console.blank(3)
        return None
    if command == "/status":
        cmd_status(argparse.Namespace(json=False, json_output=False), runtime)
        return None
    if command == "/model":
        if argument:
            if runtime.models.switch_model(argument):
                console.success(f"Selected '{argument}' for future sessions.")
            else:
                console.error("Could not persist the model selection.")
            return None
        selected = runtime.config.get("inference", {}).get("model")
        console.info(f"Active model: {selected or 'none selected'}")
        return None
    if command == "/models":
        cmd_models(argparse.Namespace(models_command="list", json=False), runtime)
        return None
    if command == "/memory":
        cmd_memory(argparse.Namespace(memory_command="stats", json=False), runtime)
        return None
    if command == "/tools":
        cmd_tools(argparse.Namespace(tools_command="list", json=False), runtime)
        return None
    if command == "/history":
        cmd_history(argparse.Namespace(limit=5, json=False), runtime)
        return None
    if command == "/config":
        console.info(f"Configuration file: {config_file()}")
        for key in ("execution.mode", "inference.backend", "inference.model", "memory.enabled", "privacy.telemetry"):
            value = _get_key(runtime.config, key)
            console.line(f"  {key}: {value}")
        return None
    if command == "/mode":
        if argument in {item.value for item in ExecutionMode}:
            state["mode"] = argument
            console.success(f"Execution mode set to {argument}.")
        else:
            console.error("Unknown mode. Choose from: " + ", ".join(item.value for item in ExecutionMode))
        return None
    if command == "/plan":
        state["plan_next"] = True
        console.info("The next message will be planned without execution.")
        return None
    if command == "/stop":
        state["cancel"] = True
        console.warning("Cancellation requested; the current bounded step will stop.")
        return None
    if command == "/debug":
        state["debug"] = not state.get("debug", False)
        console.info(f"Debug output {'enabled' if state.get('debug') else 'disabled'}.")
        return None
    if command == "/doctor":
        cmd_doctor(argparse.Namespace(json=False), runtime)
        return None
    if command == "/audit":
        cmd_audit(argparse.Namespace(limit=10, json=False), runtime)
        return None
    console.info("Unknown command. Type /help for the list.")
    return None


def _get_key(config: Dict[str, Any], dotted: str) -> Any:
    section, _, name = dotted.partition(".")
    section_data = config.get(section)
    if not isinstance(section_data, dict):
        return None
    return section_data.get(name)


def run_chat(runtime: Runtime, args: argparse.Namespace) -> int:
    console = runtime.console
    state: Dict[str, Any] = {"mode": getattr(args, "mode", None) or runtime.config.get("execution", {}).get("mode", "interactive")}
    console.rule("KaliMind AI interactive session")
    console.muted("Type /help for commands. Nothing destructive runs without explicit approval.")
    while True:
        try:
            prompt = input(console.primary("kalimind> ")).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not prompt:
            continue
        if prompt.startswith("/"):
            if _handle_slash(runtime, prompt, state) is False:
                break
            continue
        plan_only = state.pop("plan_next", False)
        mode = "plan" if plan_only else (state.get("mode") or "interactive")
        cancel = threading.Event() if state.pop("cancel", False) else None
        dry_run = bool(getattr(args, "dry_run", False))
        streamed = False

        def stream_chunk(chunk: str) -> None:
            nonlocal streamed
            streamed = True
            print(chunk, end="", flush=True)

        try:
            response = runtime.agent.respond(
                prompt,
                mode=mode,
                dry_run=dry_run,
                approval_callback=runtime.approval,
                cancel_event=cancel,
                stream_callback=stream_chunk,
            )
        except Exception as exc:
            console.error(f"Request failed: {exc}")
            continue
        print()
        if streamed:
            if response.deterministic_text:
                print(response.deterministic_text)
        else:
            print(response.text)
        print()
        if response.report is not None:
            for step in response.report.steps:
                console.status_line(step.status, f"{step.title} (exit {step.exit_code})")
        if runtime.memory is not None:
            try:
                runtime.memory.add_turn(runtime.session_id, "user", prompt)
                runtime.memory.add_turn(runtime.session_id, "assistant", response.text[:4000])
            except Exception:
                pass
    return 0


def cmd_ask(args: argparse.Namespace, runtime: Runtime) -> int:
    mode = getattr(args, "mode", None) or "chat"
    if getattr(args, "json", False):
        response = runtime.agent.respond(args.question, mode=mode)
        _emit_json(response.to_dict())
        return 0

    streamed = False

    def stream_chunk(chunk: str) -> None:
        nonlocal streamed
        streamed = True
        print(chunk, end="", flush=True)

    response = runtime.agent.respond(
        args.question,
        mode=mode,
        stream_callback=stream_chunk if getattr(args, "stream", False) else None,
    )
    if streamed:
        print()
        if response.deterministic_text:
            print(response.deterministic_text)
    else:
        print(response.text)
    return 0


def cmd_plan(args: argparse.Namespace, runtime: Runtime) -> int:
    mode = getattr(args, "mode", None) or "plan"
    response = runtime.agent.respond(args.task, mode=mode)
    if getattr(args, "json", False):
        _emit_json(response.to_dict())
        return 0
    if response.plan is not None:
        for step in response.plan.steps:
            command = step.command.command_line if step.command else "(no command)"
            print(f"{step.index + 1}. [{step.risk.value}] {step.title}")
            print(f"   {command}")
            if step.verification is not None:
                print(f"   verify: {step.verification.description}")
        print()
    print(response.text)
    return 0


def cmd_run(args: argparse.Namespace, runtime: Runtime) -> int:
    mode = getattr(args, "mode", None) or "interactive"
    response = runtime.agent.respond(
        args.task,
        mode=mode,
        dry_run=bool(getattr(args, "dry_run", False)),
        approval_callback=runtime.approval,
    )
    if getattr(args, "json", False):
        _emit_json(response.to_dict())
        return 0
    if response.report is not None:
        print(f"Task {response.report.task_id}: {response.report.status}")
        for step in response.report.steps:
            line = f"- [{step.status}] {step.title}"
            if step.exit_code is not None:
                line += f" (exit {step.exit_code})"
            print(line)
            if step.verification is not None:
                print(f"    verification: {step.verification.notes}")
        print()
    print(response.text)
    return 0


# ----------------------------------------------------------------------
# Entry point
# ----------------------------------------------------------------------


def _emit_json(payload: Any) -> None:
    print(json.dumps(payload, indent=2, ensure_ascii=False, default=str))


def _print_help() -> None:
    text = """
KaliMind AI - local-first autonomous terminal intelligence for Kali Linux.

Usage:
  kalimind chat
  kalimind ask "why is my internet not working?"
  kalimind plan "install VLC"
  kalimind run "check my NVIDIA GPU"
  kalimind tui
  kalimind status | doctor | benchmark | update
  kalimind tools list|search|info|refresh
  kalimind models list|select|info|benchmark
  kalimind memory list|search|export|clear|stats
  kalimind history | audit
  kalimind config show|path|set
  kalimind version

Execution modes:
  chat       explanations only; no commands run
  suggest    command suggestions with explanations
  plan       display the workflow without executing
  interactive read-only diagnostics run; changes need approval
  auto       bounded low-risk tasks; changes still need approval
  offline    disable network operations
  safe       read-only operations only
  debug      verbose diagnostics (same safety rules)

Safety:
  The language model never decides permissions. Every command passes the
  deterministic policy engine, structural validation and explicit approval
  for privileged or state-changing operations. Sudo passwords are never stored.
"""
    print(text.strip())


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    command = getattr(args, "command", None)
    if command is None:
        parser.print_help()
        return 0
    if command == "help":
        _print_help()
        return 0
    if command == "version":
        return _version_only()
    try:
        require_non_root()
    except RuntimeError as exc:
        print(f"KaliMind AI: {exc}", file=sys.stderr)
        return 3
    if command == "tui" and not is_supported_kali():
        _print_compatibility()
        return 3
    if not is_supported_kali() and command not in {"doctor", "config"}:
        _print_compatibility()
        return 3
    try:
        runtime = build_runtime(args)
        configure_logging(
            runtime.config.get("logging", {}).get("level", "INFO"),
            runtime.config.get("logging", {}).get("file"),
        )
        _print_banner(runtime, args)
        if command == "chat":
            return run_chat(runtime, args)
        if command == "ask":
            return cmd_ask(args, runtime)
        if command == "plan":
            return cmd_plan(args, runtime)
        if command == "run":
            return cmd_run(args, runtime)
        if command == "tui":
            return cmd_tui(args, runtime)
        if command == "status":
            return cmd_status(args, runtime)
        if command == "doctor":
            return cmd_doctor(args, runtime)
        if command == "benchmark":
            return cmd_benchmark(args, runtime)
        if command == "update":
            return cmd_update(args, runtime)
        if command == "tools":
            return cmd_tools(args, runtime)
        if command == "models":
            return cmd_models(args, runtime)
        if command == "memory":
            return cmd_memory(args, runtime)
        if command == "history":
            return cmd_history(args, runtime)
        if command == "audit":
            return cmd_audit(args, runtime)
        if command == "config":
            return cmd_config(args, runtime)
    except ConfigError as exc:
        print(f"Configuration error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("\nInterrupted.", file=sys.stderr)
        return 130
    except Exception as exc:
        LOGGER.debug("Unhandled error", exc_info=True)
        print(f"KaliMind AI error: {exc}", file=sys.stderr)
        return 1
    parser.print_help()
    return 0


def _version_only() -> int:
    print(f"KaliMind AI {VERSION}")
    print("Author: Dinesh Pathro")
    print("Repository: https://github.com/mrdineshpathro/KaliMind-AI")
    return 0


def _print_compatibility() -> None:
    message = (
        "KaliMind AI officially supports Kali Linux only.\n"
        f"Detected: {_detected_os_summary()}\n"
        "No system changes were made. Install Kali Linux or run this application inside "
        "a Kali Linux virtual machine or WSL environment."
    )
    print(message, file=sys.stderr)


def _detected_os_summary() -> str:
    try:
        info = collect()
        return f"{info.os.pretty_name or info.os.name} {info.os.version} (kernel {info.os.kernel})"
    except Exception:
        return "unknown distribution"
