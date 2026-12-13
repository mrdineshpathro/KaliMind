"""Filesystem inspection and bounded mutation adapters."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase
from kalimind.tools.registry import ToolArgumentError
from kalimind.tools.schemas import ActionSpec, bool_arg, enum_arg, int_arg, path_arg, string_arg


class FilesAdapter(AdapterBase):
    name = "files"
    category = "file_management"
    description = "Read-only file inspection plus explicitly approved, path-scoped mutations."
    documentation_source = "man pages for the underlying core utilities"

    def __init__(self) -> None:
        super().__init__()

    def executable(self):
        return None

    def available(self) -> bool:
        from kalimind.tools.adapters.common import resolve_executable

        return resolve_executable("ls") is not None or resolve_executable("cat") is not None

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "list": ActionSpec(
                "list",
                "List directory entries.",
                arguments={
                    "path": path_arg("path", "Directory to list."),
                    "all": bool_arg("all", "Include hidden entries."),
                },
            ),
            "cat": ActionSpec("cat", "Print a small text file.", arguments={"path": path_arg("path", "File to read.")}),
            "head": ActionSpec("head", "Show the first lines of a file.", arguments={"path": path_arg("path", "File to read."), "lines": int_arg("lines", "Number of lines.", default=50)}),
            "tail": ActionSpec("tail", "Show the last lines of a file.", arguments={"path": path_arg("path", "File to read."), "lines": int_arg("lines", "Number of lines.", default=100)}),
            "wc": ActionSpec("wc", "Count lines, words and bytes.", arguments={"path": path_arg("path", "File to inspect.")}),
            "stat": ActionSpec("stat", "Show file metadata and permissions.", arguments={"path": path_arg("path", "File or directory.")}),
            "file_type": ActionSpec("file_type", "Detect file type.", arguments={"path": path_arg("path", "File to inspect.")}),
            "grep": ActionSpec(
                "grep",
                "Search a file for a pattern.",
                arguments={
                    "path": path_arg("path", "File to search."),
                    "pattern": string_arg("pattern", "Pattern to search for; '|' separates alternatives."),
                    "ignore_case": bool_arg("ignore_case", "Case-insensitive search.", default=True),
                },
            ),
            "find": ActionSpec(
                "find",
                "Find files matching size or name criteria.",
                arguments={
                    "path": path_arg("path", "Directory to search."),
                    "pattern": string_arg("pattern", "Optional file name glob.", default="*"),
                    "min_size_mb": int_arg("min_size_mb", "Minimum file size in megabytes.", default=0),
                    "recursive": bool_arg("recursive", "Recurse into subdirectories.", default=True),
                },
            ),
            "disk_usage": ActionSpec("disk_usage", "Show filesystem capacity and usage."),
            "du": ActionSpec("du", "Show directory usage.", arguments={"path": path_arg("path", "Directory to measure."), "depth": int_arg("depth", "Maximum depth.", default=1)}),
            "hash": ActionSpec("hash", "Compute a file checksum.", arguments={"path": path_arg("path", "File to hash."), "algorithm": enum_arg("algorithm", "Hash algorithm.", default="sha256", allowed_values=["sha256", "md5", "sha1"])}),
            "diff": ActionSpec("diff", "Compare two text files.", arguments={"left": path_arg("left", "First file."), "right": path_arg("right", "Second file.")}),
            "mkdir": ActionSpec("mkdir", "Create a directory.", arguments={"path": path_arg("path", "Directory to create."), "parents": bool_arg("parents", "Create missing parents.", default=True)}),
            "touch": ActionSpec("touch", "Create an empty file or update its timestamp.", arguments={"path": path_arg("path", "File to create or update.")}),
            "cp": ActionSpec("cp", "Copy a file or directory.", arguments={"source": path_arg("source", "Source path."), "destination": path_arg("destination", "Destination path."), "recursive": bool_arg("recursive", "Recurse into directories.", default=True)}),
            "mv": ActionSpec("mv", "Move or rename a file or directory.", arguments={"source": path_arg("source", "Source path."), "destination": path_arg("destination", "Destination path.")}),
            "ln": ActionSpec("ln", "Create a symbolic link.", arguments={"target": path_arg("target", "Link target."), "link": path_arg("link", "Link path.")}),
            "remove": ActionSpec("remove", "Remove a file or directory.", arguments={"path": path_arg("path", "Path to remove."), "recursive": bool_arg("recursive", "Recurse into directories.", default=True)}),
            "chmod": ActionSpec("chmod", "Change file mode bits.", arguments={"path": path_arg("path", "File or directory."), "mode": string_arg("mode", "Numeric mode such as 755.", required=True)}),
            "chown": ActionSpec("chown", "Change file ownership.", arguments={"path": path_arg("path", "File or directory."), "owner": string_arg("owner", "user or user:group.", required=True)}),
            "readlink": ActionSpec("readlink", "Resolve a symbolic link.", arguments={"path": path_arg("path", "Link to resolve.")}),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        risk = RiskLevel.LOW
        if action in {"mkdir", "touch", "cp", "mv", "ln"}:
            risk = RiskLevel.MEDIUM
        if action in {"remove", "chmod", "chown"}:
            risk = RiskLevel.HIGH

        if action == "list":
            executable = self._resolve("ls")
            command = ["-la"] if arguments.get("all") else ["-l"]
            return self._build(executable, [*command, str(arguments["path"])], risk=risk, purpose="List directory contents", action=action)
        if action == "cat":
            executable = self._resolve("cat")
            return self._build(executable, [str(arguments["path"])], risk=risk, purpose="Read file", action=action)
        if action == "head":
            executable = self._resolve("head")
            return self._build(executable, ["-n", str(arguments.get("lines", 50)), str(arguments["path"])], risk=risk, purpose="Read file head", action=action)
        if action == "tail":
            executable = self._resolve("tail")
            return self._build(executable, ["-n", str(arguments.get("lines", 100)), str(arguments["path"])], risk=risk, purpose="Read file tail", action=action)
        if action == "wc":
            executable = self._resolve("wc")
            return self._build(executable, ["-l", str(arguments["path"])], risk=risk, purpose="Count lines", action=action)
        if action == "stat":
            executable = self._resolve("stat")
            return self._build(executable, ["-c", "%A %U:%G %s %n", str(arguments["path"])], risk=risk, purpose="Inspect file metadata", action=action)
        if action == "file_type":
            executable = self._resolve("file")
            return self._build(executable, ["-b", str(arguments["path"])], risk=risk, purpose="Detect file type", action=action)
        if action == "grep":
            executable = self._resolve("grep")
            patterns = [part for part in str(arguments.get("pattern", "")).split("|") if part]
            command = ["-n"]
            if arguments.get("ignore_case", True):
                command.append("-i")
            for pattern in patterns:
                command.extend(["-e", pattern])
            command.append(str(arguments["path"]))
            return self._build(executable, command, risk=risk, purpose="Search file contents", action=action)
        if action == "find":
            executable = self._resolve("find")
            pattern = str(arguments.get("pattern", "*"))
            min_size = int(arguments.get("min_size_mb", 0) or 0)
            command = ["-xdev"]
            if arguments.get("recursive", True):
                command.append("-type")
                command.append("f")
            if min_size > 0:
                command.extend(["-size", f"+{min_size}M"])
            if pattern and pattern != "*":
                command.extend(["-name", pattern])
            command.append(str(arguments["path"]))
            return self._build(executable, command, risk=risk, purpose="Find files", action=action)
        if action == "disk_usage":
            executable = self._resolve("df")
            return self._build(executable, ["-h"], risk=risk, purpose="Show filesystem usage", action=action)
        if action == "du":
            executable = self._resolve("du")
            command = ["-sh"]
            depth = int(arguments.get("depth", 1) or 0)
            if depth > 0:
                command = ["-h", "--max-depth", str(depth)]
            command.append(str(arguments["path"]))
            return self._build(executable, command, risk=risk, purpose="Measure directory usage", action=action)
        if action == "hash":
            algorithm = str(arguments.get("algorithm", "sha256")).lower()
            binary = {"sha256": "sha256sum", "sha1": "sha1sum", "md5": "md5sum"}.get(algorithm, algorithm)
            executable = self._resolve(binary)
            return self._build(executable, [str(arguments["path"])], risk=risk, purpose="Compute checksum", action=action)
        if action == "diff":
            executable = self._resolve("diff")
            return self._build(executable, ["-u", str(arguments["left"]), str(arguments["right"])], risk=risk, purpose="Compare files", action=action)
        if action == "mkdir":
            executable = self._resolve("mkdir")
            command = ["-p"] if arguments.get("parents", True) else []
            command.append(str(arguments["path"]))
            return self._build(executable, command, risk=risk, purpose="Create directory", action=action)
        if action == "touch":
            executable = self._resolve("touch")
            return self._build(executable, [str(arguments["path"])], risk=risk, purpose="Create or update file", action=action)
        if action == "cp":
            executable = self._resolve("cp")
            command = ["-a"] if arguments.get("recursive", True) else []
            command.extend([str(arguments["source"]), str(arguments["destination"])])
            return self._build(executable, command, risk=risk, purpose="Copy path", action=action)
        if action == "mv":
            executable = self._resolve("mv")
            return self._build(executable, [str(arguments["source"]), str(arguments["destination"])], risk=risk, purpose="Move path", action=action)
        if action == "ln":
            executable = self._resolve("ln")
            return self._build(executable, ["-s", str(arguments["target"]), str(arguments["link"])], risk=risk, purpose="Create symbolic link", action=action)
        if action == "remove":
            executable = self._resolve("rm")
            command = ["-r"] if arguments.get("recursive", True) else []
            command.append(str(arguments["path"]))
            return self._build(executable, command, risk=risk, purpose="Remove path", action=action)
        if action == "chmod":
            mode = str(arguments.get("mode", ""))
            if not _numeric_mode(mode):
                raise ToolArgumentError("chmod mode must be a numeric octal value such as 755")
            executable = self._resolve("chmod")
            return self._build(executable, [mode, str(arguments["path"])], risk=risk, purpose="Change permissions", action=action)
        if action == "chown":
            executable = self._resolve("chown")
            return self._build(executable, [str(arguments["owner"]), str(arguments["path"])], risk=risk, purpose="Change ownership", action=action)
        if action == "readlink":
            executable = self._resolve("readlink")
            return self._build(executable, ["-f", str(arguments["path"])], risk=risk, purpose="Resolve link", action=action)
        raise ToolArgumentError(f"Unsupported files action: {action}")

    def documentation(self) -> str:
        return (
            "Read-only actions: list, cat, head, tail, wc, stat, file_type, grep, find, disk_usage, du, hash, diff. "
            "Mutating actions (mkdir, touch, cp, mv, ln, remove, chmod, chown) are risk-classified and require approval."
        )


def _numeric_mode(value: str) -> bool:
    return bool(__import__("re").fullmatch(r"[0-7]{3,4}", value))
