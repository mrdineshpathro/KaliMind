"""SQLite memory tests."""

from __future__ import annotations

import pytest

from kalimind.memory.database import MemoryDatabase


@pytest.fixture
def database(tmp_path):
    db = MemoryDatabase(tmp_path / "memory.db")
    yield db
    db.close()


def test_add_memory_and_retrieve(database: MemoryDatabase) -> None:
    record = database.add_memory(
        title="DNS",
        content="The resolver was down because the interface had no address.",
        category="network",
        commands=["cat /etc/resolv.conf"],
        tool_names=["network"],
        confidence=0.8,
    )
    assert record.id > 0
    assert record.title == "DNS"
    assert record.success_count == 1
    assert database.get_memory(record.id) is not None


def test_duplicate_content_is_merged(database: MemoryDatabase) -> None:
    first = database.add_memory("Same", "Identical content")
    second = database.add_memory("Same", "Identical content")
    assert first.id == second.id


def test_feedback_changes_confidence(database: MemoryDatabase) -> None:
    record = database.add_memory("Gateway", "Ping failed", category="network", confidence=0.5)
    assert database.record_feedback(record.id, helpful=True) is True
    assert database.record_feedback(record.id, helpful=False) is True
    updated = database.get_memory(record.id)
    assert updated is not None
    assert updated.confidence != 0.5
    assert updated.success_count == 2
    assert updated.failure_count == 1


def test_search_is_ranked(database: MemoryDatabase) -> None:
    database.add_memory("DNS failure", "resolv.conf missing nameserver", category="network")
    database.add_memory("Disk pressure", "inode usage near full", category="file")
    results = database.search("DNS resolv nameserver", limit=2)
    assert results
    assert results[0].category == "network"


def test_memory_is_redacted_before_persistence(tmp_path) -> None:
    db = MemoryDatabase(tmp_path / "memory.db")
    record = db.add_memory("Token", "api_key=sk-" + "a" * 24, category="security")
    assert "sk-" not in record.content
    db.close()


def test_failure_outcome_increments_failure_counter(database: MemoryDatabase) -> None:
    record = database.add_memory("Gateway", "Ping failed", category="network", outcome="failure")
    assert record.failure_count == 1
    assert record.success_count == 0
