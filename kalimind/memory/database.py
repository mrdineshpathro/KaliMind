"""SQLite-backed persistent memory.

Memory is local-only, user-controlled and explicitly separated from model
training. Stored commands are historical data: they are revalidated by the
deterministic security policy before any reuse.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from kalimind.security.redaction import sanitize_for_memory
from kalimind.utils.fs import ensure_parent
from kalimind.utils.logging import get_logger

LOGGER = get_logger("memory")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class MemoryRecord:
    id: int
    category: str
    title: str
    content: str
    commands: List[str] = field(default_factory=list)
    tool_names: List[str] = field(default_factory=list)
    confidence: float = 0.5
    importance: float = 0.5
    success_count: int = 0
    failure_count: int = 0
    created_at: str = ""
    updated_at: str = ""
    last_used_at: Optional[str] = None
    expires_at: Optional[str] = None
    status: str = "active"
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def memory_id(self) -> str:
        return f"mem-{self.id:06d}"

    def is_expired(self) -> bool:
        if not self.expires_at:
            return False
        try:
            return datetime.fromisoformat(self.expires_at) <= datetime.now(timezone.utc)
        except ValueError:
            return False

    def to_dict(self) -> dict[str, Any]:
        return {
            "memory_id": self.memory_id,
            "id": self.id,
            "category": self.category,
            "title": self.title,
            "content": self.content,
            "commands": list(self.commands),
            "tool_names": list(self.tool_names),
            "confidence": self.confidence,
            "importance": self.importance,
            "success_count": self.success_count,
            "failure_count": self.failure_count,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "last_used_at": self.last_used_at,
            "expires_at": self.expires_at,
            "status": self.status,
            "metadata": dict(self.metadata),
        }


class MemoryDatabase:
    """Local memory store with full-text search and optional feedback."""

    def __init__(self, path: str | Path = ":memory:", fts: bool = True) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            ensure_parent(Path(self.path))
        self._lock = threading.RLock()
        self._connection = sqlite3.connect(self.path, check_same_thread=False, timeout=30)
        self._connection.row_factory = sqlite3.Row
        self.fts_available = False
        self._initialize(fts=fts)

    def _initialize(self, fts: bool = True) -> None:
        with self._lock:
            self._connection.executescript(
                """
                CREATE TABLE IF NOT EXISTS memories (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    category TEXT NOT NULL DEFAULT 'general',
                    title TEXT NOT NULL,
                    content TEXT NOT NULL,
                    normalized_hash TEXT UNIQUE,
                    commands TEXT NOT NULL DEFAULT '[]',
                    tool_names TEXT NOT NULL DEFAULT '[]',
                    confidence REAL NOT NULL DEFAULT 0.5,
                    importance REAL NOT NULL DEFAULT 0.5,
                    success_count INTEGER NOT NULL DEFAULT 0,
                    failure_count INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    last_used_at TEXT,
                    expires_at TEXT,
                    status TEXT NOT NULL DEFAULT 'active',
                    metadata TEXT NOT NULL DEFAULT '{}'
                );
                CREATE INDEX IF NOT EXISTS idx_memories_category ON memories(category);
                CREATE INDEX IF NOT EXISTS idx_memories_confidence ON memories(confidence DESC);
                CREATE TABLE IF NOT EXISTS feedback (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    memory_id INTEGER NOT NULL REFERENCES memories(id) ON DELETE CASCADE,
                    helpful INTEGER,
                    note TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS conversations (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    session_id TEXT NOT NULL,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_conversations_session ON conversations(session_id, id);
                """
            )
            if fts:
                try:
                    self._connection.execute(
                        "CREATE VIRTUAL TABLE IF NOT EXISTS memories_fts USING fts5(title, content, category, rowid INTEGER)"
                    )
                    self.fts_available = True
                except sqlite3.OperationalError:
                    self.fts_available = False
            self._connection.commit()

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------

    def add_memory(
        self,
        title: str,
        content: str,
        *,
        category: str = "general",
        commands: Optional[Iterable[str]] = None,
        tool_names: Optional[Iterable[str]] = None,
        confidence: float = 0.5,
        importance: float = 0.5,
        expires_at: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
        dedupe: bool = True,
        outcome: str = "success",
    ) -> MemoryRecord:
        safe_content = sanitize_for_memory(content)
        safe_title = sanitize_for_memory(title, 300)
        normalized = " ".join(safe_content.lower().split())
        command_list = [sanitize_for_memory(str(item), 500) for item in (commands or [])]
        tool_list = sorted({str(item) for item in (tool_names or [])})
        now = _utc_now()
        with self._lock:
            existing = None
            if dedupe and normalized:
                row = self._connection.execute(
                    "SELECT id FROM memories WHERE normalized_hash = ?", (hashlib_like(normalized),)
                ).fetchone()
                if row is not None:
                    existing = row["id"]
            if existing is not None:
                if outcome == "failure":
                    self._connection.execute(
                        """UPDATE memories SET failure_count = failure_count + 1, confidence = MAX(0.05, confidence - 0.02),
                           updated_at = ?, last_used_at = ? WHERE id = ?""",
                        (now, now, existing),
                    )
                else:
                    self._connection.execute(
                        """UPDATE memories SET success_count = success_count + 1, confidence = MIN(0.99, confidence + 0.02),
                           updated_at = ?, last_used_at = ? WHERE id = ?""",
                        (now, now, existing),
                    )
                self._connection.commit()
                record = self.get_memory(existing)
                if record is None:
                    raise RuntimeError("memory record disappeared during update")
                return record
            success_count = 0 if outcome == "failure" else 1
            failure_count = 1 if outcome == "failure" else 0
            cursor = self._connection.execute(
                """INSERT INTO memories
                   (category, title, content, normalized_hash, commands, tool_names, confidence, importance,
                    success_count, failure_count, created_at, updated_at, expires_at, metadata)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    category,
                    safe_title,
                    safe_content,
                    hashlib_like(normalized),
                    json.dumps(command_list),
                    json.dumps(tool_list),
                    max(0.0, min(1.0, float(confidence))),
                    max(0.0, min(1.0, float(importance))),
                    success_count,
                    failure_count,
                    now,
                    now,
                    expires_at,
                    json.dumps(metadata or {}, ensure_ascii=False),
                ),
            )
            memory_id = int(cursor.lastrowid or 0)
            self._connection.commit()
            self._fts_sync("insert", memory_id, safe_title, safe_content, category)
            record = self.get_memory(memory_id)
        if record is None:
            raise RuntimeError("memory record disappeared after insert")
        return record

    def get_memory(self, memory_id: int) -> Optional[MemoryRecord]:
        with self._lock:
            row = self._connection.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        return self._row_to_record(row) if row else None

    def update_memory(
        self,
        memory_id: int,
        *,
        title: Optional[str] = None,
        content: Optional[str] = None,
        confidence: Optional[float] = None,
        importance: Optional[float] = None,
        status: Optional[str] = None,
        expires_at: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> Optional[MemoryRecord]:
        with self._lock:
            current = self.get_memory(memory_id)
            if current is None:
                return None
            new_title = sanitize_for_memory(title, 300) if title is not None else current.title
            new_content = sanitize_for_memory(content) if content is not None else current.content
            self._connection.execute(
                """UPDATE memories SET title = ?, content = ?, normalized_hash = ?, confidence = ?,
                   importance = ?, status = ?, expires_at = ?, updated_at = ?, metadata = ?
                   WHERE id = ?""",
                (
                    new_title,
                    new_content,
                    hashlib_like(" ".join(new_content.lower().split())),
                    max(0.0, min(1.0, confidence if confidence is not None else current.confidence)),
                    max(0.0, min(1.0, importance if importance is not None else current.importance)),
                    status if status is not None else current.status,
                    expires_at if expires_at is not None else current.expires_at,
                    _utc_now(),
                    json.dumps(metadata if metadata is not None else current.metadata, ensure_ascii=False),
                    memory_id,
                ),
            )
            self._connection.commit()
            self._fts_sync("delete", memory_id, current.title, current.content, current.category)
            self._fts_sync("insert", memory_id, new_title, new_content, current.category)
            return self.get_memory(memory_id)

    def delete_memory(self, memory_id: int) -> bool:
        with self._lock:
            existing = self.get_memory(memory_id)
            if existing is None:
                return False
            self._connection.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
            self._connection.commit()
            if self.fts_available:
                try:
                    self._connection.execute("DELETE FROM memories_fts WHERE rowid = ?", (memory_id,))
                    self._connection.commit()
                except sqlite3.OperationalError:
                    pass
            return True

    def clear(self) -> None:
        with self._lock:
            self._connection.execute("DELETE FROM memories")
            self._connection.commit()
            if self.fts_available:
                try:
                    self._connection.execute("DELETE FROM memories_fts")
                    self._connection.commit()
                except sqlite3.OperationalError:
                    pass

    def count(self, *, category: Optional[str] = None, include_expired: bool = False) -> int:
        query = "SELECT COUNT(*) AS total FROM memories WHERE status = 'active'"
        params: list[Any] = []
        if category:
            query += " AND category = ?"
            params.append(category)
        if not include_expired:
            query += " AND (expires_at IS NULL OR expires_at > ?)"
            params.append(_utc_now())
        with self._lock:
            row = self._connection.execute(query, params).fetchone()
        return int(row["total"]) if row else 0

    def list_memories(self, limit: int = 50, *, category: Optional[str] = None) -> List[MemoryRecord]:
        query = "SELECT * FROM memories WHERE status = 'active'"
        params: list[Any] = []
        if category:
            query += " AND category = ?"
            params.append(category)
        query += " AND (expires_at IS NULL OR expires_at > ?) ORDER BY updated_at DESC LIMIT ?"
        params.extend([_utc_now(), int(limit)])
        with self._lock:
            rows = self._connection.execute(query, params).fetchall()
        return [self._row_to_record(row) for row in rows]

    # ------------------------------------------------------------------
    # Search
    # ------------------------------------------------------------------

    def search(
        self,
        query: str,
        *,
        limit: int = 10,
        categories: Optional[Iterable[str]] = None,
        include_expired: bool = False,
    ) -> List[MemoryRecord]:
        limit = max(1, int(limit))
        query_tokens = _tokens(query)
        if not query_tokens:
            category = next(iter(categories)) if categories else None
            return self.list_memories(limit=limit, category=category)
        candidates: Dict[int, MemoryRecord] = {}
        if self.fts_available:
            try:
                placeholders = " OR ".join('"' + token.replace('"', '""') + '"' for token in query_tokens[:8])
                sql = (
                    "SELECT m.* FROM memories_fts f JOIN memories m ON m.id = f.rowid "
                    "WHERE memories_fts MATCH ? AND m.status = 'active' "
                )
                params: list[Any] = [placeholders]
                if categories:
                    cats = list(categories)
                    sql += f"AND m.category IN ({','.join('?' for _ in cats)}) "
                    params.extend(cats)
                sql += "ORDER BY bm25(memories_fts) LIMIT ?"
                params.append(max(30, limit * 4))
                with self._lock:
                    rows = self._connection.execute(sql, params).fetchall()
                for row in rows:
                    record = self._row_to_record(row)
                    if not record.is_expired() or include_expired:
                        candidates[record.id] = record
            except sqlite3.OperationalError:
                candidates = {}
        if len(candidates) < limit:
            # Lexical fallback keeps retrieval useful when FTS5 is unavailable.
            like_clauses = " OR ".join("LOWER(content) LIKE ?" for _ in query_tokens[:5])
            sql = (
                "SELECT * FROM memories WHERE status = 'active' AND ("
                + like_clauses
                + ") "
            )
            params = [f"%{token}%" for token in query_tokens[:5]]
            if not include_expired:
                sql += "AND (expires_at IS NULL OR expires_at > ?) "
                params.append(_utc_now())
            sql += "ORDER BY updated_at DESC LIMIT ?"
            params.append(max(30, limit * 4))
            with self._lock:
                rows = self._connection.execute(sql, params).fetchall()
            for row in rows:
                record = self._row_to_record(row)
                candidates.setdefault(record.id, record)
        scored = []
        for record in candidates.values():
            score = _score_record(record, query_tokens)
            if score > 0:
                scored.append((score, record))
        scored.sort(key=lambda item: (-item[0], item[1].updated_at, item[1].id))
        selected = [record for _, record in scored[:limit]]
        if selected:
            now = _utc_now()
            with self._lock:
                for record in selected:
                    self._connection.execute("UPDATE memories SET last_used_at = ? WHERE id = ?", (now, record.id))
            self._connection.commit()
        return selected

    # ------------------------------------------------------------------
    # Conversation history
    # ------------------------------------------------------------------

    def add_turn(self, session_id: str, role: str, content: str) -> None:
        with self._lock:
            self._connection.execute(
                "INSERT INTO conversations (session_id, role, content, created_at) VALUES (?, ?, ?, ?)",
                (session_id, role, sanitize_for_memory(content, 4000), _utc_now()),
            )
            self._connection.commit()

    def recent_turns(self, session_id: str, limit: int = 20) -> List[dict[str, str]]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT role, content, created_at FROM conversations WHERE session_id = ? ORDER BY id DESC LIMIT ?",
                (session_id, int(limit)),
            ).fetchall()
        return [
            {"role": row["role"], "content": row["content"], "created_at": row["created_at"]}
            for row in reversed(rows)
        ]

    # ------------------------------------------------------------------
    # Feedback
    # ------------------------------------------------------------------

    def record_feedback(self, memory_id: int, helpful: Optional[bool], note: str = "") -> bool:
        if self.get_memory(memory_id) is None:
            return False
        with self._lock:
            self._connection.execute(
                "INSERT INTO feedback (memory_id, helpful, note, created_at) VALUES (?, ?, ?, ?)",
                (memory_id, None if helpful is None else (1 if helpful else 0), note, _utc_now()),
            )
            delta = 0.03 if helpful else -0.05
            success_delta = 1 if helpful else 0
            failure_delta = 0 if helpful else 1
            self._connection.execute(
                "UPDATE memories SET confidence = MAX(0.05, MIN(0.99, confidence + ?)), "
                "success_count = success_count + ?, failure_count = failure_count + ?, updated_at = ? WHERE id = ?",
                (delta, success_delta, failure_delta, _utc_now(), memory_id),
            )
            self._connection.commit()
        return True

    def feedback_stats(self, memory_id: int) -> dict[str, Any]:
        with self._lock:
            rows = self._connection.execute(
                "SELECT helpful, COUNT(*) AS total FROM feedback WHERE memory_id = ? GROUP BY helpful",
                (memory_id,),
            ).fetchall()
        stats = {"positive": 0, "negative": 0, "neutral": 0}
        for row in rows:
            if row["helpful"] == 1:
                stats["positive"] = int(row["total"])
            elif row["helpful"] == 0:
                stats["negative"] = int(row["total"])
            else:
                stats["neutral"] = int(row["total"])
        return stats

    def recent_feedback(self, limit: int = 20) -> List[dict[str, Any]]:
        with self._lock:
            rows = self._connection.execute(
                """SELECT f.memory_id, f.helpful, f.note, f.created_at, m.title
                   FROM feedback f JOIN memories m ON m.id = f.memory_id
                   ORDER BY f.id DESC LIMIT ?""",
                (int(limit),),
            ).fetchall()
        return [
            {"memory_id": row["memory_id"], "helpful": row["helpful"], "note": row["note"], "title": row["title"], "created_at": row["created_at"]}
            for row in rows
        ]

    # ------------------------------------------------------------------
    # Export / import
    # ------------------------------------------------------------------

    def export_json(self, destination: str | Path) -> Path:
        payload = [record.to_dict() for record in self.list_memories(limit=100_000)]
        from kalimind.utils.jsonio import write_json

        return write_json(Path(destination), payload)

    def import_json(self, source: str | Path) -> int:
        from kalimind.utils.jsonio import read_json

        payload = read_json(Path(source), default=[])
        if not isinstance(payload, list):
            raise ValueError("Memory import expects a JSON array")
        imported = 0
        for item in payload:
            if not isinstance(item, dict) or "content" not in item:
                continue
            self.add_memory(
                str(item.get("title", "Imported memory")),
                str(item.get("content", "")),
                category=str(item.get("category", "general")),
                commands=item.get("commands") or [],
                tool_names=item.get("tool_names") or [],
                confidence=float(item.get("confidence", 0.5) or 0.5),
                importance=float(item.get("importance", 0.5) or 0.5),
                metadata=item.get("metadata") or {},
                dedupe=True,
            )
            imported += 1
        return imported

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _row_to_record(self, row: sqlite3.Row) -> MemoryRecord:
        try:
            commands = json.loads(row["commands"] or "[]")
        except ValueError:
            commands = []
        try:
            tools = json.loads(row["tool_names"] or "[]")
        except ValueError:
            tools = []
        try:
            metadata = json.loads(row["metadata"] or "{}")
        except ValueError:
            metadata = {}
        return MemoryRecord(
            id=int(row["id"]),
            category=row["category"],
            title=row["title"],
            content=row["content"],
            commands=[str(item) for item in commands] if isinstance(commands, list) else [],
            tool_names=[str(item) for item in tools] if isinstance(tools, list) else [],
            confidence=float(row["confidence"]),
            importance=float(row["importance"]),
            success_count=int(row["success_count"]),
            failure_count=int(row["failure_count"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            last_used_at=row["last_used_at"],
            expires_at=row["expires_at"],
            status=row["status"],
            metadata=metadata if isinstance(metadata, dict) else {},
        )

    def _fts_sync(self, operation: str, memory_id: int, title: str, content: str, category: str) -> None:
        if not self.fts_available:
            return
        try:
            if operation == "insert":
                self._connection.execute(
                    "INSERT INTO memories_fts (rowid, title, content, category) VALUES (?, ?, ?, ?)",
                    (memory_id, title, content, category),
                )
            elif operation == "delete":
                self._connection.execute("DELETE FROM memories_fts WHERE rowid = ?", (memory_id,))
        except sqlite3.OperationalError:
            pass

    def close(self) -> None:
        with self._lock:
            try:
                self._connection.close()
            except sqlite3.Error:
                pass

    def __del__(self):  # pragma: no cover
        try:
            self.close()
        except Exception:
            pass


def hashlib_like(text: str) -> str:
    import hashlib

    return hashlib.sha256(text.encode("utf-8", errors="replace")).hexdigest()


def _tokens(text: str) -> List[str]:
    import re

    return [token for token in re.findall(r"[a-z0-9_]{3,}", text.lower())]


def _score_record(record: MemoryRecord, query_tokens: List[str]) -> float:
    haystack = (record.title + " " + record.content).lower()
    hits = sum(1 for token in query_tokens if token in haystack)
    if hits == 0:
        return 0.0
    lexical = hits / len(query_tokens)
    confidence = max(0.0, min(1.0, record.confidence))
    importance = max(0.0, min(1.0, record.importance))
    return round(lexical * 0.6 + confidence * 0.25 + importance * 0.15, 4)
