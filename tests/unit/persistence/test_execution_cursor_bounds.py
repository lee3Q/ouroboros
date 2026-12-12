"""SQLite execution bounds against an independent datetime and ID oracle."""

from contextlib import closing
from datetime import UTC, datetime
from itertools import product
import json
from pathlib import Path
import sqlite3

from ouroboros.persistence.event_store import EventStore


async def test_mixed_execution_cursor_windows(tmp_path: Path) -> None:
    path = tmp_path / "windows.db"
    store = EventStore(f"sqlite+aiosqlite:///{path}")
    await store.initialize()
    try:
        second = "2025-12-31 23:59:59"
        kind = "execution.ac.route_paused"
        # Both bare and fractional peers lie on either side of the middle ID.
        rows = [
            ("a", "run", {}, ""),
            ("b", "child", {"execution_id": "run"}, ".000000"),
            ("c", "child", {"parent_execution_id": "run"}, ""),
            ("d", "run", {}, ".000000"),
            ("e", "run", {}, ""),
            ("f", "run", {}, ".000001"),
            ("g", "run", {}, ".000001"),
            ("h", "run", {}, ".999999"),
        ]
        keys = []
        with closing(sqlite3.connect(path)) as db, db:
            insert = (
                "INSERT INTO events(id,aggregate_type,aggregate_id,event_type,payload,timestamp)"
                " VALUES(?,?,?,?,?,?)"
            )
            for name, scope, data, suffix in reversed(rows):
                stamp = second + suffix
                payload = json.dumps(dict(data, keep=True))
                db.execute(insert, (name, "execution", scope, kind, payload, stamp))
                keys.append((datetime.fromisoformat(stamp).replace(tzinfo=UTC), name))
            for name, aggregate, scope, event, keep in [
                ("aa", "session", "run", kind, True),
                ("ab", "execution", "other", kind, True),
                ("ac", "execution", "run", "other", True),
                ("ad", "execution", "run", kind, False),
            ]:
                db.execute(
                    insert, (name, aggregate, scope, event, json.dumps({"keep": keep}), second)
                )
        keys.sort()
        for after, through in product([None, *keys], repeat=2):
            expected = [
                name
                for ts, name in keys
                if (after is None or (ts, name) > after)
                and (through is None or (ts, name) <= through)
            ]
            result = await store.query_execution_related_events(
                "run",
                kind,
                limit=None,
                chronological=True,
                cursor_after=after,
                cursor_through=through,
                payload_equals={"keep": True},
            )
            assert [row.id for row in result] == expected, (after, through)
        untyped = await store.query_execution_related_events(
            "run",
            chronological=True,
            cursor_after=keys[0],
            cursor_through=keys[2],
            offset=1,
            limit=2,
        )
        assert [row.id for row in untyped] == ["ad", "b"]
    finally:
        await store.close()
