"""Measure normal EventStore initialization and single-event commits on disk."""

from contextlib import closing
import sqlite3
from time import perf_counter

import n2

from ouroboros.events.base import BaseEvent
from ouroboros.persistence.event_store import EventStore


def layout():
    with closing(sqlite3.connect(n2.path)) as db:
        indexes = [row[1] for row in db.execute("PRAGMA index_list(events)")]
        sizes = dict(db.execute("SELECT name,sum(pgsize) FROM dbstat GROUP BY name"))
        return {name: sizes[name] for name in sorted(indexes)}


async def lifecycle(n, kind):
    url = f"sqlite+aiosqlite:///{n2.path}"
    if kind == "upgrade":
        n2.seed(n, "mixed")
    times = []
    for step in range(2):
        store = EventStore(url)
        start = perf_counter()
        await store.initialize()
        times.append(round(1000 * (perf_counter() - start), 3))
        await store.close()
        if step == 0:
            if kind == "fresh":
                with closing(sqlite3.connect(n2.path)) as db, db:
                    db.executemany(
                        "INSERT INTO events(id,aggregate_type,aggregate_id,event_type,payload,"
                        "timestamp) VALUES(?,'execution',?,?,?,?)",
                        n2.fixture(n, "mixed"),
                    )
            names = list(layout())
            with closing(sqlite3.connect(n2.path)) as db:
                schema = db.execute("SELECT * FROM sqlite_master ORDER BY name").fetchall()
        else:
            assert names == list(layout())
            with closing(sqlite3.connect(n2.path)) as db:
                assert db.execute("SELECT * FROM sqlite_master ORDER BY name").fetchall() == schema

    store = EventStore(url)
    await store.initialize()
    samples = []
    captured = []

    @n2.sa.event.listens_for(store._engine.sync_engine, "before_cursor_execute")
    def capture(_conn, _cursor, sql, params, _context, _many):
        if "FROM events" in sql and len(captured) < 3:
            captured.append((sql, params))

    try:
        keys = sorted(
            (n2.datetime.fromisoformat(ts), i) for i, _, _, _, ts in n2.fixture(n, "mixed")
        )
        got = [
            e.id
            async for e in n2.replay(store, execution_id="run", event_type=n2.event, page_size=64)
        ]
        assert got == [i for _, i in keys]
        for i in range(100):
            row = BaseEvent(
                id=f"append-{i}",
                aggregate_type="execution",
                aggregate_id="run",
                type=n2.event,
                data={"value": i},
                timestamp=n2.start,
            )
            start = perf_counter()
            await store.append(row)
            samples.append(round((perf_counter() - start) * 1000, 4))
    finally:
        await store.close()
    with closing(sqlite3.connect(n2.path)) as db:
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert db.execute("SELECT count(*) FROM events WHERE id LIKE 'append-%'").fetchone() == (
            100,
        )
        sql, params = captured[2]
        plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, params)]
        size = n2.path.stat().st_size
        indexes = layout()
        # Disposable SQL-only disk probe after all product operations.
        start = perf_counter()
        db.execute(
            "CREATE INDEX probe ON events(event_type, CASE WHEN length(timestamp)=19 "
            "THEN timestamp||'.000000' ELSE timestamp END,id)"
        )
        index_ms = round((perf_counter() - start) * 1000, 3)
        probe_bytes = db.execute("SELECT sum(pgsize) FROM dbstat WHERE name='probe'").fetchone()[0]
    return {
        "n": n,
        "kind": kind,
        "init_ms": times,
        "append_ms": samples,
        "indexes": indexes,
        "bytes": size,
        "exact": True,
        "plan": plan,
        "sql": sql,
        "args": params,
        "probe_bytes": probe_bytes,
        "probe_ms": index_ms,
    }
