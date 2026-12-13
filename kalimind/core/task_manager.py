"""Persistent task records, step history and approval checkpoints."""

from __future__ import annotations

import sqlite3
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Optional

from kalimind.utils.fs import ensure_parent
from kalimind.utils.logging import get_logger

LOGGER = get_logger("tasks")


class TaskStatus(str, Enum):
    PENDING = "pending"
    PLANNING = "planning"
    AWAITING_APPROVAL = "awaiting_approval"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class TaskStep:
    position: int
    title: str
    status: str
    command: str = ""
    exit_code: Optional[int] = None
    output_summary: str = ""
    verification: str = ""
    started_at: str = ""
    finished_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "position": self.position,
            "title": self.title,
            "status": self.status,
            "command": self.command,
            "exit_code": self.exit_code,
            "output_summary": self.output_summary,
            "verification": self.verification,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
        }


@dataclass
class TaskRecord:
    id: str
    objective: str
    status: str
    mode: str = ""
    created_at: str = ""
    updated_at: str = ""
    summary: str = ""
    steps: list[TaskStep] = field(default_factory=list)
    approvals: list[dict[str, Any]] = field(default_factory=list)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class TaskStore:
    """SQLite-backed task history; safe to call from any thread."""

    def __init__(self, path: Optional[str | Path] = None) -> None:
        self.path = Path(path).expanduser() if path else Path(":memory:")
        if str(self.path) != ":memory:":
            ensure_parent(self.path)
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(str(self.path), check_same_thread=False, timeout=30)
        self._connection.row_factory = sqlite3.Row
        self._initialize()

    def _initialize(self) -> None:
        with self._lock:
            self._connection.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS tasks (
                    id TEXT PRIMARY KEY,
                    objective TEXT NOT NULL,
                    status TEXT NOT NULL,
                    mode TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    summary TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS task_steps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    position INTEGER NOT NULL,
                    title TEXT NOT NULL,
                    status TEXT NOT NULL,
                    command TEXT NOT NULL DEFAULT '',
                    exit_code INTEGER,
                    output_summary TEXT NOT NULL DEFAULT '',
                    verification TEXT NOT NULL DEFAULT '',
                    started_at TEXT NOT NULL DEFAULT '',
                    finished_at TEXT NOT NULL DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS task_approvals (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    task_id TEXT NOT NULL REFERENCES tasks(id) ON DELETE CASCADE,
                    command TEXT NOT NULL,
                    risk TEXT NOT NULL DEFAULT '',
                    decision TEXT NOT NULL,
                    decided_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
                CREATE INDEX IF NOT EXISTS idx_steps_task ON task_steps(task_id, position);
                """
            )
            self._connection.commit()

    def create_task(self, objective: str, mode: str = "") -> str:
        task_id = "task-" + uuid.uuid4().hex[:10]
        now = _utc_now()
        with self._lock:
            self._connection.execute(
                "INSERT INTO tasks (id, objective, status, mode, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (task_id, objective, TaskStatus.PENDING.value, mode, now, now),
            )
            self._connection.commit()
        return task_id

    def update_status(self, task_id: str, status: TaskStatus | str, summary: str = "") -> None:
        if isinstance(status, TaskStatus):
            value = status.value
        else:
            try:
                value = TaskStatus(str(status).lower()).value
            except ValueError:
                value = str(status).lower()
        now = _utc_now()
        with self._lock:
            self._connection.execute(
                "UPDATE tasks SET status = ?, updated_at = ?, summary = CASE WHEN ? != '' THEN ? ELSE summary END WHERE id = ?",
                (value, now, summary, summary, task_id),
            )
            self._connection.commit()

    def add_step(
        self,
        task_id: str,
        position: int,
        title: str,
        status: str,
        command: str = "",
        exit_code: Optional[int] = None,
        output_summary: str = "",
        verification: str = "",
    ) -> None:
        with self._lock:
            self._connection.execute(
                """INSERT INTO task_steps
                   (task_id, position, title, status, command, exit_code, output_summary, verification,
                    started_at, finished_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (task_id, position, title, status, command, exit_code, output_summary, verification, _utc_now(), _utc_now()),
            )
            self._connection.execute("UPDATE tasks SET updated_at = ? WHERE id = ?", (_utc_now(), task_id))
            self._connection.commit()

    def record_approval(self, task_id: str, command: str, risk: str, decision: str) -> None:
        with self._lock:
            self._connection.execute(
                "INSERT INTO task_approvals (task_id, command, risk, decision, decided_at) VALUES (?, ?, ?, ?, ?)",
                (task_id, command, risk, decision, _utc_now()),
            )
            self._connection.commit()

    def get_task(self, task_id: str) -> Optional[TaskRecord]:
        with self._lock:
            row = self._connection.execute("SELECT * FROM tasks WHERE id = ?", (task_id,)).fetchone()
            if row is None:
                return None
            step_rows = self._connection.execute(
                "SELECT * FROM task_steps WHERE task_id = ? ORDER BY position", (task_id,)
            ).fetchall()
            approval_rows = self._connection.execute(
                "SELECT * FROM task_approvals WHERE task_id = ? ORDER BY id", (task_id,)
            ).fetchall()
        steps = [
            TaskStep(
                position=step["position"],
                title=step["title"],
                status=step["status"],
                command=step["command"],
                exit_code=step["exit_code"],
                output_summary=step["output_summary"],
                verification=step["verification"],
                started_at=step["started_at"],
                finished_at=step["finished_at"],
            )
            for step in step_rows
        ]
        approvals = [
            {
                "command": item["command"],
                "risk": item["risk"],
                "decision": item["decision"],
                "decided_at": item["decided_at"],
            }
            for item in approval_rows
        ]
        return TaskRecord(
            id=row["id"],
            objective=row["objective"],
            status=row["status"],
            mode=row["mode"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            summary=row["summary"],
            steps=steps,
            approvals=approvals,
        )

    def list_tasks(self, limit: int = 20) -> list[TaskRecord]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT id FROM tasks ORDER BY updated_at DESC LIMIT ?", (int(limit),)
            ).fetchall()
            records = []
            for row in rows:
                record = self.get_task(row["id"])
                if record is not None:
                    records.append(record)
            return records

    def cancel_task(self, task_id: str) -> bool:
        existing = self.get_task(task_id)
        if existing is None:
            return False
        self.update_status(task_id, TaskStatus.CANCELLED, existing.summary or "Cancelled by user")
        return True

    def export_report(self, task_id: str, destination: str | Path) -> Optional[Path]:
        record = self.get_task(task_id)
        if record is None:
            return None
        payload = {
            "task_id": record.id,
            "objective": record.objective,
            "status": record.status,
            "mode": record.mode,
            "created_at": record.created_at,
            "updated_at": record.updated_at,
            "summary": record.summary,
            "steps": [step.to_dict() for step in record.steps],
            "approvals": record.approvals,
        }
        from kalimind.utils.jsonio import write_json

        target = write_json(Path(destination), payload)
        return target

    def close(self) -> None:
        with self._lock:
            try:
                self._connection.close()
            except sqlite3.Error:
                pass

    def __del__(self):  # pragma: no cover - best effort
        try:
            self.close()
        except Exception:
            pass
