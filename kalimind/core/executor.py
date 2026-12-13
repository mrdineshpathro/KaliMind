"""Structured, non-shell subprocess execution with bounded resources.

Security properties:

* Commands are always executed as argument vectors (``shell=False``).
* Shell metacharacters are rejected before spawning a process.
* Working directories are validated and must stay inside approved roots.
* Timeouts and cancellation terminate the whole process group.
* Output is streamed to callbacks and truncated to a bounded size.
"""

from __future__ import annotations

import codecs
import os
import selectors
import signal
import subprocess
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Optional

from kalimind.security.policy import CommandSpec, PolicyEngine
from kalimind.security.redaction import Redactor
from kalimind.security.sudo_broker import SudoBroker
from kalimind.security.validator import CommandValidator
from kalimind.utils.text import truncate


class CommandExecutionError(RuntimeError):
    """Raised when a command cannot be executed safely."""


class CommandValidationError(CommandExecutionError):
    """Raised when structural validation fails."""


class PermissionDeniedError(CommandExecutionError):
    """Raised when the deterministic policy denies execution."""


@dataclass
class ExecutionResult:
    spec: CommandSpec
    exit_code: Optional[int] = None
    stdout: str = ""
    stderr: str = ""
    duration: float = 0.0
    timed_out: bool = False
    cancelled: bool = False
    truncated: bool = False
    started_at: str = ""
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return self.exit_code == 0 and not self.timed_out and not self.cancelled

    @property
    def succeeded(self) -> bool:
        return self.ok

    def combined_output(self) -> str:
        parts = []
        if self.stdout:
            parts.append(self.stdout)
        if self.stderr:
            parts.append(self.stderr)
        return "\n".join(parts)

    def summary(self, limit: int = 500) -> str:
        return truncate(self.combined_output().strip(), limit, marker="\n… [output truncated]")

    def redacted(self, limit: int = 4000) -> dict[str, Any]:
        redactor = Redactor()
        return {
            "command": redactor.redact(self.spec.command_line),
            "exit_code": self.exit_code,
            "stdout": redactor.redact(truncate(self.stdout, limit)),
            "stderr": redactor.redact(truncate(self.stderr, limit)),
            "timed_out": self.timed_out,
            "cancelled": self.cancelled,
            "duration": round(self.duration, 3),
        }


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _apply_resource_limits(spec: CommandSpec) -> None:
    if not spec.resource_limits:
        return
    import resource

    limits = spec.resource_limits
    cpu_seconds = limits.get("cpu_seconds")
    if cpu_seconds:
        resource.setrlimit(resource.RLIMIT_CPU, (int(cpu_seconds), int(cpu_seconds) + 1))
    address_space = limits.get("address_space_mb")
    if address_space:
        soft = int(address_space) * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (soft, soft))


class CommandExecutor:
    """Execute validated command specifications."""

    def __init__(
        self,
        config: Optional[Mapping[str, Any]] = None,
        validator: Optional[CommandValidator] = None,
        policy: Optional[PolicyEngine] = None,
        audit: Any = None,
        broker: Optional[SudoBroker] = None,
        output_limit: Optional[int] = None,
    ) -> None:
        self.config = dict(config or {})
        execution = self.config.get("execution", {})
        self.output_limit = int(output_limit or execution.get("output_limit", 65536))
        approved = execution.get("approved_directories") or []
        self.validator = validator or CommandValidator(approved_directories=approved)
        mode = execution.get("mode", "interactive")
        self.policy = policy or PolicyEngine(mode=mode, config=self.config)
        self.audit = audit
        self.broker = broker or SudoBroker()
        self._cancelled: set[str] = set()
        self._lock = threading.Lock()

    def cancel_run(self, run_id: str) -> None:
        with self._lock:
            self._cancelled.add(run_id)

    def _is_cancelled(self, cancel_event: Optional[threading.Event], run_id: str) -> bool:
        return run_id in self._cancelled or (cancel_event is not None and cancel_event.is_set())

    def execute(
        self,
        spec: CommandSpec,
        *,
        on_stdout: Optional[Callable[[str], None]] = None,
        on_stderr: Optional[Callable[[str], None]] = None,
        cancel_event: Optional[threading.Event] = None,
        stdin_text: Optional[str] = None,
        dry_run: bool = False,
        allow_privilege: bool = False,
        approval_granted: bool = False,
        run_id: str = "",
    ) -> ExecutionResult:
        started = time.monotonic()
        started_at = _utc_now()

        if dry_run or bool(self.config.get("execution", {}).get("dry_run")):
            return ExecutionResult(
                spec=spec,
                exit_code=0,
                stdout=f"[dry-run] Would execute: {spec.command_line}\n",
                duration=time.monotonic() - started,
                started_at=started_at,
                metadata={"dry_run": True},
            )

        if not spec.executable:
            raise CommandExecutionError("Command has no executable")
        if spec.requires_sudo and not allow_privilege:
            raise PermissionDeniedError(
                "Privileged command rejected: explicit approval and sudo handling are required"
            )

        decision = self.policy.evaluate(spec, approval_granted=approval_granted)
        if not decision.allowed:
            raise PermissionDeniedError(decision.reason)

        validation = self.validator.validate(spec)
        if not validation.valid:
            raise CommandValidationError("; ".join(validation.errors))

        target = spec
        if spec.requires_sudo:
            target = self.broker.elevated_spec_if_needed(spec)
        if target.timeout is None:
            configured = self.config.get("execution", {}).get("command_timeout")
            if configured:
                target.timeout = float(configured)

        password_buffer: list[str] = []
        if target.metadata.get("sudo_password_stdin"):
            password = self.broker.request_password()
            password_buffer.append(password)
            stdin_text = password + "\n"
        elif stdin_text is None and target.allow_stdin:
            stdin_text = ""

        try:
            process = subprocess.Popen(
                [target.executable, *target.arguments],
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
                text=False,
                bufsize=0,
                cwd=target.working_directory or None,
                start_new_session=True,
                preexec_fn=lambda: _apply_resource_limits(target),
            )
        except FileNotFoundError as exc:
            raise CommandExecutionError(f"Executable not found: {target.executable}") from exc
        except PermissionError as exc:
            raise CommandExecutionError(f"Permission denied launching {target.executable}") from exc
        except OSError as exc:
            raise CommandExecutionError(f"Unable to launch command: {exc}") from exc

        if stdin_text is not None and process.stdin is not None:
            try:
                process.stdin.write(stdin_text.encode("utf-8", errors="replace"))
                process.stdin.flush()
            except OSError:
                pass
            finally:
                try:
                    process.stdin.close()
                except OSError:
                    pass
                if password_buffer:
                    stdin_text = "\x00" * len(stdin_text)

        stdout_parts: list[str] = []
        stderr_parts: list[str] = []
        truncated = False
        timed_out = False
        cancelled = False
        stdout_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        stderr_decoder = codecs.getincrementaldecoder("utf-8")("replace")
        selector = selectors.DefaultSelector()
        streams = {"stdout": process.stdout, "stderr": process.stderr}
        for name, stream in streams.items():
            if stream is not None:
                selector.register(stream.fileno(), selectors.EVENT_READ, name)

        deadline = None
        if target.timeout:
            deadline = time.monotonic() + float(target.timeout)

        def _append(name: str, text: str) -> None:
            nonlocal truncated
            if not text:
                return
            parts = stdout_parts if name == "stdout" else stderr_parts
            current = "".join(parts)
            remaining = self.output_limit - len(current)
            if remaining <= 0:
                truncated = True
                return
            if len(text) > remaining:
                parts.append(text[:remaining])
                truncated = True
            else:
                parts.append(text)
            callback = on_stdout if name == "stdout" else on_stderr
            if callback is not None:
                try:
                    callback(text)
                except Exception:
                    pass

        try:
            while True:
                if self._is_cancelled(cancel_event, run_id):
                    cancelled = True
                    _terminate_process(process)
                    break
                if deadline is not None and time.monotonic() >= deadline:
                    timed_out = True
                    _terminate_process(process)
                    break
                if process.poll() is not None:
                    # Drain any bytes still buffered in the pipes.
                    drained = False
                    for name, stream in streams.items():
                        if stream is None:
                            continue
                        try:
                            data = os.read(stream.fileno(), 65536)
                        except OSError:
                            data = b""
                        if data:
                            drained = True
                            text = (stdout_decoder if name == "stdout" else stderr_decoder).decode(data)
                            _append(name, text)
                    if not drained:
                        break
                    continue
                try:
                    events = selector.select(timeout=0.2)
                except OSError:
                    events = []
                for key, _ in events:
                    candidate = key.fileobj
                    try:
                        data = os.read(candidate if isinstance(candidate, int) else candidate.fileno(), 65536)
                    except OSError:
                        data = b""
                    if not data:
                        continue
                    name = key.data
                    text = (stdout_decoder if name == "stdout" else stderr_decoder).decode(data)
                    _append(name, text)
        finally:
            try:
                selector.close()
            except Exception:
                pass
            for stream in streams.values():
                if stream is not None:
                    try:
                        stream.close()
                    except OSError:
                        pass

        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:  # pragma: no cover - defensive
            _terminate_process(process, force=True)
            process.wait(timeout=5)

        for decoder, name in ((stdout_decoder, "stdout"), (stderr_decoder, "stderr")):
            tail = decoder.decode(b"", final=True)
            if tail:
                _append(name, tail)

        if password_buffer:
            clear_password(password_buffer)
        for cleanup in target.metadata.get("cleanup_paths", ()):
            try:
                Path(cleanup).unlink(missing_ok=True)
            except OSError:
                pass

        result = ExecutionResult(
            spec=target,
            exit_code=process.returncode,
            stdout="".join(stdout_parts),
            stderr="".join(stderr_parts),
            duration=time.monotonic() - started,
            timed_out=timed_out,
            cancelled=cancelled,
            truncated=truncated,
            started_at=started_at,
            metadata={"pid": process.pid, "elevated": bool(target.metadata.get("elevated"))},
        )
        if self.audit is not None:
            try:
                self.audit.record(
                    "command.executed",
                    command=result.spec.command_line,
                    tool=result.spec.tool,
                    risk=result.spec.risk.value,
                    exit_code=result.exit_code,
                    duration=round(result.duration, 3),
                    timed_out=result.timed_out,
                    cancelled=result.cancelled,
                    output_summary=truncate(result.summary(200), 200),
                    elevated=result.metadata.get("elevated", False),
                )
            except Exception:
                pass
        return result

    async def execute_async(
        self,
        spec: CommandSpec,
        *,
        on_stdout: Optional[Callable[[str], None]] = None,
        on_stderr: Optional[Callable[[str], None]] = None,
        cancel_event: Optional[threading.Event] = None,
        stdin_text: Optional[str] = None,
        allow_privilege: bool = False,
        approval_granted: bool = False,
        timeout: Optional[float] = None,
    ) -> ExecutionResult:
        """Asynchronous counterpart used by interactive front-ends."""

        import asyncio

        if spec.requires_sudo and not allow_privilege:
            raise PermissionDeniedError("Privileged command requires explicit approval")
        decision = self.policy.evaluate(spec, approval_granted=approval_granted)
        if not decision.allowed:
            raise PermissionDeniedError(decision.reason)
        validation = self.validator.validate(spec)
        if not validation.valid:
            raise CommandValidationError("; ".join(validation.errors))

        target = spec
        if spec.requires_sudo:
            target = self.broker.elevated_spec_if_needed(spec)
        if target.timeout is None:
            configured = self.config.get("execution", {}).get("command_timeout")
            if configured:
                target.timeout = float(configured)
            if target.metadata.get("sudo_password_stdin") and stdin_text is None:
                password = self.broker.request_password()
                stdin_text = password + "\n"

        started = time.monotonic()
        started_at = _utc_now()
        process = await asyncio.create_subprocess_exec(
            target.executable,
            *target.arguments,
            stdin=asyncio.subprocess.PIPE if stdin_text is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=target.working_directory or None,
        )
        if stdin_text is not None and process.stdin is not None:
            process.stdin.write(stdin_text.encode("utf-8", errors="replace"))
            await process.stdin.drain()
            process.stdin.close()

        async def _reader(stream: Any, callback: Optional[Callable[[str], None]]) -> str:
            if stream is None:  # pragma: no cover - defensive
                return ""
            chunks: list[str] = []
            while True:
                data = await stream.readline()
                if not data:
                    break
                text = data.decode("utf-8", errors="replace")
                if len("".join(chunks)) < self.output_limit:
                    chunks.append(text)
                if callback is not None:
                    try:
                        callback(text)
                    except Exception:
                        pass
            return "".join(chunks)

        wait_timeout = timeout if timeout is not None else (target.timeout or self.config.get("execution", {}).get("command_timeout"))
        try:
            if wait_timeout:
                await asyncio.wait_for(process.wait(), timeout=float(wait_timeout))
                timed_out = False
            else:
                await process.wait()
                timed_out = False
        except asyncio.TimeoutError:
            timed_out = True
            process.kill()
            await process.wait()

        stdout, stderr = await asyncio.gather(
            _reader(process.stdout, on_stdout), _reader(process.stderr, on_stderr)
        )
        result = ExecutionResult(
            spec=target,
            exit_code=process.returncode,
            stdout=stdout,
            stderr=stderr,
            duration=time.monotonic() - started,
            timed_out=timed_out,
            cancelled=bool(cancel_event and cancel_event.is_set()),
            started_at=started_at,
        )
        if self.audit is not None:
            try:
                self.audit.record(
                    "command.executed.async",
                    command=result.spec.command_line,
                    exit_code=result.exit_code,
                    duration=round(result.duration, 3),
                    timed_out=result.timed_out,
                )
            except Exception:
                pass
        return result


def _terminate_process(process: subprocess.Popen, force: bool = False) -> None:
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGKILL if force else signal.SIGTERM)
    except (ProcessLookupError, PermissionError, OSError):
        try:
            process.kill()
        except OSError:
            pass
    try:
        process.wait(timeout=2 if not force else 1)
    except subprocess.TimeoutExpired:  # pragma: no cover
        try:
            os.killpg(os.getpgid(process.pid), signal.SIGKILL)
        except OSError:
            pass


def clear_password(memory: list[str]) -> None:
    for index in range(len(memory)):
        memory[index] = "\x00"
