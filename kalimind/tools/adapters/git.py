"""Git inspection and controlled repository operations."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from kalimind.security.policy import CommandSpec, RiskLevel
from kalimind.tools.adapters.common import AdapterBase
from kalimind.tools.registry import ToolArgumentError
from kalimind.tools.schemas import ActionSpec, int_arg, string_arg


class GitAdapter(AdapterBase):
    name = "git"
    category = "git_github"
    description = "Read-only repository inspection plus explicitly approved local and external operations."
    documentation_source = "man git"

    def __init__(self) -> None:
        super().__init__()

    def executable(self):
        return None

    def available(self) -> bool:
        from kalimind.tools.adapters.common import resolve_executable

        return resolve_executable("git") is not None

    def _git(self, path: str) -> str:
        return self._resolve("git")

    def actions(self) -> Mapping[str, ActionSpec]:
        return {
            "status": ActionSpec("status", "Show working tree status.", arguments={"path": string_arg("path", "Repository path.", default=".")}),
            "diff": ActionSpec("diff", "Show unstaged or staged changes.", arguments={"path": string_arg("path", "Repository path.", default="."), "staged": string_arg("staged", "Set to 'true' to show staged changes.", default="false")}),
            "log": ActionSpec("log", "Show recent commit history.", arguments={"path": string_arg("path", "Repository path.", default="."), "limit": int_arg("limit", "Number of commits.", default=10)}),
            "show": ActionSpec("show", "Show a commit or object.", arguments={"path": string_arg("path", "Repository path.", default="."), "ref": string_arg("ref", "Commit hash, tag or branch.", required=True)}),
            "rev_parse": ActionSpec("rev_parse", "Show the repository top-level directory.", arguments={"path": string_arg("path", "Repository path.", default=".")}),
            "remote_list": ActionSpec("remote_list", "List configured remotes.", arguments={"path": string_arg("path", "Repository path.", default=".")}),
            "branch_list": ActionSpec("branch_list", "List local branches.", arguments={"path": string_arg("path", "Repository path.", default=".")}),
            "config_get": ActionSpec("config_get", "Read one Git configuration value.", arguments={"path": string_arg("path", "Repository path.", default="."), "key": string_arg("key", "Configuration key, for example user.name.", required=True)}),
            "add": ActionSpec("add", "Stage files.", arguments={"path": string_arg("path", "Repository path.", default="."), "files": string_arg("files", "Space-separated paths to stage.", required=True)}, risk=RiskLevel.MEDIUM),
            "commit": ActionSpec("commit", "Create a local commit.", arguments={"path": string_arg("path", "Repository path.", default="."), "message": string_arg("message", "Commit message.", required=True)}, risk=RiskLevel.MEDIUM),
            "fetch": ActionSpec("fetch", "Fetch from a remote.", arguments={"path": string_arg("path", "Repository path.", default="."), "remote": string_arg("remote", "Remote name.", default="origin")}, risk=RiskLevel.HIGH, network=True),
            "pull": ActionSpec("pull", "Pull and fast-forward a branch.", arguments={"path": string_arg("path", "Repository path.", default="."), "remote": string_arg("remote", "Remote name.", default="origin"), "branch": string_arg("branch", "Branch name.", default=None)}, risk=RiskLevel.HIGH, network=True),
            "push": ActionSpec("push", "Push commits to a remote.", arguments={"path": string_arg("path", "Repository path.", default="."), "remote": string_arg("remote", "Remote name.", default="origin"), "branch": string_arg("branch", "Branch name.", default=None)}, risk=RiskLevel.HIGH, network=True),
            "stash_list": ActionSpec("stash_list", "List stashes.", arguments={"path": string_arg("path", "Repository path.", default=".")}),
        }

    def build_command(self, action: str, arguments: Mapping[str, Any]) -> CommandSpec:
        self._validate(action, arguments)
        executable = self._git(str(arguments.get("path", ".")))
        if action == "status":
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "status", "--short", "--branch"], risk=RiskLevel.LOW, purpose="Show repository status", action=action)
        if action == "diff":
            command = ["-C", str(arguments.get("path", ".")), "diff"]
            if str(arguments.get("staged", "false")).lower() in {"1", "true", "yes"}:
                command.append("--staged")
            return self._build(executable, command, risk=RiskLevel.LOW, purpose="Show changes", action=action)
        if action == "log":
            limit = int(arguments.get("limit", 10) or 10)
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "--no-pager", "log", "-n", str(limit), "--oneline"], risk=RiskLevel.LOW, purpose="Show history", action=action)
        if action == "show":
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "show", "--stat", str(arguments["ref"])], risk=RiskLevel.LOW, purpose="Show commit", action=action)
        if action == "rev_parse":
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "rev-parse", "--show-toplevel"], risk=RiskLevel.LOW, purpose="Locate repository root", action=action)
        if action == "remote_list":
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "remote", "-v"], risk=RiskLevel.LOW, purpose="List remotes", action=action)
        if action == "branch_list":
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "branch"], risk=RiskLevel.LOW, purpose="List branches", action=action)
        if action == "config_get":
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "config", "--get", str(arguments["key"])], risk=RiskLevel.LOW, purpose="Read Git configuration", action=action)
        if action == "add":
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "add", "--", str(arguments["files"])], risk=RiskLevel.MEDIUM, purpose="Stage files", action=action)
        if action == "commit":
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "commit", "-m", str(arguments["message"])], risk=RiskLevel.MEDIUM, purpose="Create commit", action=action)
        if action == "fetch":
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "fetch", str(arguments.get("remote", "origin"))], risk=RiskLevel.HIGH, network=True, purpose="Fetch remote refs", action=action)
        if action == "pull":
            command = ["-C", str(arguments.get("path", ".")), "pull", "--ff-only", str(arguments.get("remote", "origin"))]
            if arguments.get("branch"):
                command.append(str(arguments["branch"]))
            return self._build(executable, command, risk=RiskLevel.HIGH, network=True, purpose="Pull changes", action=action)
        if action == "push":
            command = ["-C", str(arguments.get("path", ".")), "push", str(arguments.get("remote", "origin"))]
            if arguments.get("branch"):
                command.append(str(arguments["branch"]))
            return self._build(executable, command, risk=RiskLevel.HIGH, network=True, purpose="Push commits", action=action)
        if action == "stash_list":
            return self._build(executable, ["-C", str(arguments.get("path", ".")), "stash", "list"], risk=RiskLevel.LOW, purpose="List stashes", action=action)
        raise ToolArgumentError(f"Unsupported git action: {action}")

    def documentation(self) -> str:
        return (
            "git status/diff/log/show/remote/branch/config are read-only. add/commit are local changes; "
            "fetch/pull/push contact the network and require explicit approval; push is externally visible."
        )
