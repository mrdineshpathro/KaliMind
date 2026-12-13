"""Audit-log tests."""

from __future__ import annotations

import json

from kalimind.security.audit import AuditLogger


def test_audit_records_are_jsonl_and_redacted(tmp_path) -> None:
    path = tmp_path / "audit.jsonl"
    logger = AuditLogger(path)
    logger.record("command.executed", command="echo password=hunter2", exit_code=0)
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    entry = json.loads(lines[0])
    assert entry["event"] == "command.executed"
    assert entry["exit_code"] == 0
    assert "hunter2" not in json.dumps(entry)
    assert logger.tail(10)[0]["event"] == "command.executed"


def test_audit_survives_unwritable_path(tmp_path) -> None:
    logger = AuditLogger(tmp_path / "missing" / "audit.jsonl")
    entry = logger.record("test.event", value="ok")
    assert entry["event"] == "test.event"
