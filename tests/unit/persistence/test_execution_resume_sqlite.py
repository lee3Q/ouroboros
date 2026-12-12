"""File-backed execution replay across the initial and current timestamp formats."""

from contextlib import closing
from pathlib import Path
import sqlite3

import pytest

from ouroboros.orchestrator.execution_event_replay import replay_execution_events_chronologically
from ouroboros.persistence import event_store
from ouroboros.persistence.event_store import EventStore

EVENT = "execution.ac.attempt_judged"


@pytest.mark.parametrize("format_kind", ["current", "initial", "mixed"])
async def test_replay_tied_execution_pages(tmp_path: Path, format_kind: str) -> None:
    path = tmp_path / "execution.db"
    initial = Path(event_store.__file__).parent / "migrations/scripts/001_initial.sql"
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(initial.read_text(encoding="utf-8"))
        # One statement gives all three rows the same CURRENT_TIMESTAMP.
        db.execute(
            "INSERT INTO events (id,aggregate_type,aggregate_id,event_type,payload) "
            "SELECT id, 'execution', scope, ?, '{}' FROM "
            "(SELECT 'b' id, 'run' scope UNION ALL SELECT 'a','run' "
            "UNION ALL SELECT 'c','run' UNION ALL SELECT 'x','other')",
            (EVENT,),
        )
        if format_kind == "current":
            db.execute("UPDATE events SET timestamp = timestamp || '.000000'")
        elif format_kind == "mixed":
            db.execute("UPDATE events SET timestamp = timestamp || '.000000' WHERE id='a'")

    store = EventStore(f"sqlite+aiosqlite:///{path}", read_only=True)
    await store.initialize()
    try:
        rows = [
            row
            async for row in replay_execution_events_chronologically(
                store, execution_id="run", event_type=EVENT, page_size=1
            )
        ]
        assert [(row.id, row.event_version) for row in rows] == [("a", 0), ("b", 0), ("c", 0)]
        bounded = await store.query_execution_related_events(
            "run",
            event_type=EVENT,
            chronological=True,
            cursor_after=(rows[0].timestamp, "a"),
            cursor_through=(rows[1].timestamp, "b"),
        )
        assert [row.id for row in bounded] == ["b"]
    finally:
        await store.close()
