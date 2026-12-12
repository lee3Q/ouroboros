"""Read the first saved Seed only, with no answer text or inferred effort."""

from pathlib import Path

from ouroboros.events.base import BaseEvent
from ouroboros.events.interview import (
    interview_completed,
    interview_response_recorded,
    interview_started,
)
from ouroboros.persistence.event_store import EventStore, sqlite_database_url
from scripts.export_interview_effort import first_seed_effort


async def test_effort_requires_evidence_and_preserves_zero(tmp_path: Path) -> None:
    db = tmp_path / "events.db"
    store = EventStore(sqlite_database_url(db))
    await store.initialize()
    unknown = {"decisions": None, "input_chars": None, "visible_turns": None}

    def saved(interview_id: str, **data: object) -> BaseEvent:
        return BaseEvent(
            type="interview.first_seed_saved",
            aggregate_type="interview",
            aggregate_id=interview_id,
            data=data,
        )

    try:
        await store.append(interview_started("one", "private", surface="cli_init"))
        await store.append(interview_response_recorded("one", 1, "private", "a" * 300))
        await store.append(interview_completed("one", 1))
        await store.append(saved("other", decisions=5))
        assert first_seed_effort(db, "one") == unknown
        assert first_seed_effort(db, "other") == unknown

        await store.append(
            saved("one", decisions=1, input_chars=0, visible_turns=1, text="private")
        )
        await store.append(saved("one", decisions=99, input_chars=42, visible_turns=101))
        assert first_seed_effort(db, "one") == {
            "decisions": 1,
            "input_chars": 0,
            "visible_turns": 1,
        }

        await store.append(interview_started("bad", "private"))
        await store.append(saved("bad", decisions=True, input_chars=-1, visible_turns="3"))
        assert first_seed_effort(db, "bad") == unknown
    finally:
        await store.close()
