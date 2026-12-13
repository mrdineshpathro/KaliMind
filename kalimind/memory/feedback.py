"""User feedback capture and confidence adjustment."""

from __future__ import annotations

from typing import Any, Dict, Optional


class FeedbackStore:
    """Thin service layer over the memory database feedback tables."""

    def __init__(self, database: Any) -> None:
        self.database = database

    def record(self, memory_id: int, helpful: Optional[bool], note: str = "") -> bool:
        return bool(self.database.record_feedback(memory_id, helpful, note))

    def stats(self, memory_id: int) -> Dict[str, Any]:
        return self.database.feedback_stats(memory_id)

    def recent(self, limit: int = 20) -> list[dict[str, Any]]:
        return self.database.recent_feedback(limit)

    def adjust_importance(self, memory_id: int, delta: float) -> bool:
        record = self.database.get_memory(memory_id)
        if record is None:
            return False
        return self.database.update_memory(memory_id, importance=max(0.0, min(1.0, record.importance + delta))) is not None
