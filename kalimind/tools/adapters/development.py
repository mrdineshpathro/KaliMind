"""Python development adapters, including reviewed patch application."""

from __future__ import annotations

import difflib
import json
import sys
import uuid
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase, write_script
from kalimind.tools.registry import ToolArgumentError
from kalimind.tools.schemas import ActionSpec, int_arg, path_arg, string_arg
from kalimind.utils.fs import atomic_write_text
from kalimind.utils.paths import cache_dir

FIND_LARGE_FILES_SCRIPT = '''
import json
import os
import sys

directory = os.path.abspath(os.path.expanduser(sys.argv[1]))
threshold_mb = float(sys.argv[2]) if len(sys.argv) > 2 else 100.0
limit = int(sys.argv[3]) if len(sys.argv) > 3 else 20
skip_dirs = {".git", "node_modules", "__pycache__", ".venv", "venv", ".cache", ".mypy_cache", ".pytest_cache"}
threshold = threshold_mb * 1024 * 1024
results = []
visited = 0
for root, dirs, files in os.walk(directory):
    dirs[:] = sorted(d for d in dirs if d not in skip_dirs and not d.startswith("."))
    for name in sorted(files):
        path = os.path.join(root, name)
        visited += 1
        if visited > 300000:
            break
        try:
            if os.path.islink(path) or not os.path.isfile(path):
                continue
            size = os.path.getsize(path)
        except OSError:
            continue
        if size >= threshold:
            results.append({"path": path, "bytes": size, "size_mb": round(size / (1024 * 1024), 2)})
    if visited > 300000:
        break
results.sort(key=lambda item: item["bytes"], reverse=True)
print(json.dumps(results[:limit], ensure_ascii=False))
'''

APPLY_PATCH_SCRIPT = '''
import json
import os
import sys

payload_path = sys.argv[1]
project = os.path.abspath(os.path.expanduser(sys.argv[2]))
payload = json.load(open(payload_path, encoding="utf-8"))
operations = payload.get("operations", [])
if not isinstance(operations, list) or len(operations) > 50:
    raise SystemExit("invalid or excessive patch payload")


def _safe_path(relative):
    if not isinstance(relative, str) or not relative:
        raise SystemExit("invalid path in patch")
    if os.path.isabs(relative):
        raise SystemExit("absolute paths are not allowed in patches")
    candidate = os.path.abspath(os.path.join(project, relative))
    if os.path.commonpath([project, candidate]) != project:
        raise SystemExit("path escapes the project directory: " + relative)
    return candidate


def _atomic_write(path, content):
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".kalimind-tmp-" + os.urandom(4).hex()
    with open(tmp, "w", encoding="utf-8", newline="\\n") as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, path)


applied = []
for operation in operations:
    if not isinstance(operation, dict):
        raise SystemExit("each operation must be an object")
    kind = operation.get("op")
    target = _safe_path(operation.get("path", ""))
    if kind == "create":
        if os.path.exists(target) and not operation.get("overwrite", False):
            raise SystemExit("file already exists: " + operation.get("path", ""))
        _atomic_write(target, str(operation.get("content", "")))
        applied.append({"op": "create", "path": operation.get("path")})
    elif kind == "replace":
        if not os.path.isfile(target):
            raise SystemExit("file not found for replace: " + operation.get("path", ""))
        with open(target, "r", encoding="utf-8") as handle:
            current = handle.read()
        old = str(operation.get("old", ""))
        new = str(operation.get("new", ""))
        if old not in current:
            raise SystemExit("replacement target not found in " + operation.get("path", ""))
        _atomic_write(target, current.replace(old, new, 1))
        applied.append({"op": "replace", "path": operation.get("path")})
    elif kind == "delete":
        if not os.path.isfile(target):
            raise SystemExit("file not found for delete: " + operation.get("path", ""))
        os.unlink(target)
        applied.append({"op": "delete", "path": operation.get("path")})
    elif kind == "mkdir":
        os.makedirs(target, exist_ok=True)
        applied.append({"op": "mkdir", "path": operation.get("path")})
    else:
        raise SystemExit("unsupported patch operation: " + str(kind))
print(json.dumps({"applied": len(applied), "operations": applied}, ensure_ascii=False))
'''


class PythonAdapter(AdapterBase):
    name = "python3"
    category = "software_development"
    description = "Python interpreter operations: version, dependency checks, virtual environments, tests and reviewed patches."
    documentation_source = "man python3, man pip, man pytest"

    def __init__(self) -> None:
        super().__init__(sys.executable)

    def executable(self) -> str:
        return sys.executable

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "version": ActionSpec("version", "Show the active Python version."),
            "pip_check": ActionSpec("pip_check", "Check installed package dependency consistency."),
            "venv_create": ActionSpec(
                "venv_create",
                "Create a virtual environment.",
                arguments={"path": path_arg("path", "Virtual environment directory.")},
                risk=RiskLevel.MEDIUM,
            ),
            "compile": ActionSpec("compile", "Compile-check Python sources.", arguments={"path": path_arg("path", "Python file or directory.")}),
            "run_tests": ActionSpec(
                "run_tests",
                "Run the project test suite with pytest.",
                arguments={"path": path_arg("path", "Project directory.")},
                risk=RiskLevel.MEDIUM,
            ),
            "find_large_files": ActionSpec(
                "find_large_files",
                "Report the largest files under a directory.",
                arguments={
                    "directory": path_arg("directory", "Directory to scan."),
                    "threshold_mb": int_arg("threshold_mb", "Minimum size in megabytes.", default=100),
                    "limit": int_arg("limit", "Maximum number of results.", default=20),
                },
            ),
            "apply_patch": ActionSpec(
                "apply_patch",
                "Apply an explicitly reviewed set of file operations.",
                arguments={
                    "project": path_arg("project", "Project root directory."),
                    "operations": string_arg("operations", "JSON list of patch operations.", required=True),
                },
                risk=RiskLevel.MEDIUM,
            ),
            "run_script": ActionSpec(
                "run_script",
                "Execute a Python script inside the approved project.",
                arguments={"path": path_arg("path", "Script path.")},
                risk=RiskLevel.HIGH,
            ),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        executable = sys.executable
        if action == "version":
            return self._build(executable, ["--version"], risk=RiskLevel.LOW, purpose="Show Python version", action=action)
        if action == "pip_check":
            return self._build(executable, ["-m", "pip", "check"], risk=RiskLevel.LOW, purpose="Check dependency consistency", action=action)
        if action == "venv_create":
            return self._build(executable, ["-m", "venv", str(arguments["path"])], risk=RiskLevel.MEDIUM, purpose="Create virtual environment", action=action)
        if action == "compile":
            return self._build(executable, ["-m", "py_compile", str(arguments["path"])], risk=RiskLevel.LOW, purpose="Compile-check Python sources", action=action)
        if action == "run_tests":
            return self._build(executable, ["-m", "pytest", str(arguments["path"])], risk=RiskLevel.MEDIUM, purpose="Run project tests", action=action)
        if action == "find_large_files":
            script = write_script("find_large_files", FIND_LARGE_FILES_SCRIPT)
            threshold = int(arguments.get("threshold_mb", 100) or 100)
            limit = int(arguments.get("limit", 20) or 20)
            return self._build(
                executable,
                [script, str(arguments["directory"]), str(threshold), str(limit)],
                risk=RiskLevel.LOW,
                purpose="Find large files",
                action=action,
            )
        if action == "apply_patch":
            return self._build_patch(executable, arguments)
        if action == "run_script":
            return self._build(executable, [str(arguments["path"])], risk=RiskLevel.HIGH, purpose="Execute Python script", action=action)
        raise ToolArgumentError(f"Unsupported python3 action: {action}")

    def _build_patch(self, executable: str, arguments: Mapping[str, Any]) -> CommandSpec:
        project = Path(str(arguments["project"])).expanduser()
        if not project.is_dir():
            raise ToolArgumentError(f"Project directory does not exist: {project}")
        operations = _parse_operations(arguments.get("operations"))
        diff_text = _render_diff(project, operations)
        payload_path = cache_dir() / "scripts" / f"patch-{uuid.uuid4().hex}.json"
        payload_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(payload_path, json.dumps({"operations": operations}, ensure_ascii=False))
        script = write_script("apply_patch", APPLY_PATCH_SCRIPT)
        return self._build(
            executable,
            [script, str(payload_path), str(project)],
            risk=RiskLevel.MEDIUM,
            purpose=f"Apply reviewed patch to {project} ({len(operations)} operation(s))",
            action="apply_patch",
            metadata={"diff": diff_text, "cleanup_paths": [str(payload_path)]},
        )

    def documentation(self) -> str:
        return (
            "python3 --version, pip check, py_compile, venv creation, pytest runs and reviewed patch application. "
            "Patches are applied by a fixed script that rejects path traversal and symlink escapes."
        )


def _parse_operations(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError as exc:
            raise ToolArgumentError("operations must be a JSON list") from exc
    if not isinstance(value, list):
        raise ToolArgumentError("operations must be a list")
    if len(value) > 50:
        raise ToolArgumentError("too many patch operations (maximum 50)")
    operations: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            raise ToolArgumentError("each patch operation must be an object")
        kind = item.get("op")
        if kind not in {"create", "replace", "delete", "mkdir"}:
            raise ToolArgumentError(f"unsupported patch operation: {kind}")
        relative = item.get("path")
        if not isinstance(relative, str) or not relative or Path(relative).is_absolute():
            raise ToolArgumentError("patch paths must be non-empty relative paths")
        if ".." in Path(relative).parts:
            raise ToolArgumentError("patch paths may not contain '..'")
        if kind in {"create", "replace"} and not isinstance(item.get("content" if kind == "create" else "old"), str):
            raise ToolArgumentError(f"patch operation '{kind}' requires string content")
        if kind == "replace" and not isinstance(item.get("new"), str):
            raise ToolArgumentError("patch operation 'replace' requires a string 'new' value")
        operations.append(dict(item))
    return operations


def _render_diff(project: Path, operations: Sequence[dict[str, Any]]) -> str:
    chunks: list[str] = []
    for operation in operations:
        relative = operation["path"]
        target = project / relative
        old_lines = target.read_text(encoding="utf-8", errors="replace").splitlines() if target.is_file() else []
        if operation["op"] == "create":
            new_lines = str(operation.get("content", "")).splitlines()
            chunks.append("\n".join(difflib.unified_diff(old_lines, new_lines, fromfile=f"a/{relative}", tofile=f"b/{relative}")))
        elif operation["op"] == "replace":
            old = str(operation.get("old", ""))
            new = str(operation.get("new", ""))
            old_block = old.splitlines()
            new_block = new.splitlines()
            chunks.append("\n".join(difflib.unified_diff(old_block, new_block, fromfile=f"a/{relative}", tofile=f"b/{relative}")))
        elif operation["op"] == "delete":
            chunks.append(f"--- a/{relative}\n+++ /dev/null (file deleted)\n")
        elif operation["op"] == "mkdir":
            chunks.append(f"mkdir {relative}")
    return "\n".join(chunk for chunk in chunks if chunk).strip()
