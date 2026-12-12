"""Check group metadata against SQLite and the public events resource."""

from contextlib import closing
from datetime import UTC, datetime, timedelta
import json
import sqlite3

import pytest

from ouroboros.events.base import BaseEvent
from ouroboros.events.evaluation import create_consensus_triggered_event
from ouroboros.mcp.resources.handlers import EventsResourceHandler
from ouroboros.persistence.event_store import EventStore

START = datetime(2025, 1, 1, tzinfo=UTC)


@pytest.fixture
async def reopened(tmp_path):
    path = tmp_path / "events.db"
    url = f"sqlite+aiosqlite:///{path}"
    store = EventStore(url)
    await store.initialize()
    try:
        trigger = create_consensus_triggered_event("run", "conflict", {"votes": 2})
        for key, group, second in [("b", "blue", 2), ("a", "red", 2), ("c", None, 1)]:
            await store.append(
                trigger.model_copy(
                    update={
                        "id": key,
                        "consensus_id": group,
                        "timestamp": START + timedelta(seconds=second),
                    }
                )
            )
        for key, session, kind, group, data in [
            ("s1", "one", "session.started", None, {"execution_id": "first"}),
            ("s2", "two", "session.started", "green", {"execution_id": "second"}),
            ("stop", "one", "session.cancelled", "red", {}),
            ("late", "one", "progress.updated", None, {"progress": {"runtime_status": "running"}}),
        ]:
            await store.append(
                BaseEvent(
                    id=key,
                    type=f"orchestrator.{kind}",
                    aggregate_type="session",
                    aggregate_id=session,
                    timestamp=START + timedelta(seconds={"stop": 3, "late": 4}.get(key, 0)),
                    consensus_id=group,
                    data=data,
                )
            )
    finally:
        await store.close()

    reader = EventStore(url)
    await reader.initialize()
    try:
        yield reader, path
    finally:
        await reader.close()


async def test_sqlite_column_and_replay(reopened):
    store, path = reopened
    with closing(sqlite3.connect(path)) as db:
        assert db.execute(
            "SELECT id, consensus_id FROM events WHERE aggregate_type='evaluation' ORDER BY id"
        ).fetchall() == [("a", "red"), ("b", "blue"), ("c", None)]

    events = await store.replay("evaluation", "run")
    assert all(isinstance(event, BaseEvent) for event in events)
    assert [event.timestamp.replace(tzinfo=UTC) for event in events] == [
        START + timedelta(seconds=n) for n in (1, 2, 2)
    ]
    assert [(event.id, event.consensus_id) for event in events] == [
        ("c", None),
        ("a", "red"),
        ("b", "blue"),
    ]
    assert events[1].type == "evaluation.consensus.triggered"
    assert events[1].data == {"trigger_type": "conflict", "trigger_details": {"votes": 2}}
    assert events[1].event_version == 1


async def test_events_resource_after_reopen(reopened):
    store, _ = reopened
    handler = EventsResourceHandler(event_store=store)
    result = (await handler.handle("ouroboros://events")).unwrap()
    rows = json.loads(result.text)["events"]
    assert {row["id"]: row["consensus_id"] for row in rows} == {
        "a": "red",
        "b": "blue",
        "c": None,
        "s1": None,
        "s2": "green",
        "stop": "red",
        "late": None,
    }


async def test_session_checkpoint_and_cancelled_snapshot(reopened):
    store, _ = reopened
    snapshots = await store.get_session_activity_snapshots()
    assert [(s.session_id, s.execution_id, s.status_event_type) for s in snapshots] == [
        ("one", "first", "orchestrator.session.cancelled"),
        ("two", "second", None),
    ]
    _, checkpoint = await store.get_events_after("session", "one", limit=1)
    tail, _ = await store.get_events_after("session", "one", checkpoint, limit=2)
    assert [(event.id, event.consensus_id) for event in tail] == [("stop", "red"), ("late", None)]


@pytest.mark.parametrize(
    "metadata, expected",
    [
        ({}, None),
        ({"consensus_id": None}, None),
        ({"consensus_id": ""}, ""),
        ({"consensus_id": "group"}, "group"),
    ],
)
def test_optional_metadata_never_inferred_from_payload(metadata, expected):
    row = {
        "id": "legacy",
        "event_type": "evaluation.consensus.triggered",
        "timestamp": START,
        "aggregate_type": "evaluation",
        "aggregate_id": "run",
        "payload": {"consensus_id": "payload-only"},
        **metadata,
    }
    event = BaseEvent.from_db_row(row)
    assert event.consensus_id == expected
    assert event.data == {"consensus_id": "payload-only"}
    assert event.event_version == 0
