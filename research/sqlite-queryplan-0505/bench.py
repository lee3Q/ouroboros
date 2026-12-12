"""One fresh Linux process and private temporary database per observation."""

import asyncio, os, sys, tempfile, sqlite3, resource, json, socket, time, math
from pathlib import Path
from datetime import datetime, timedelta
from contextlib import closing

blocked = []


def guard(name, args):
    if name in (
        "socket.connect",
        "socket.getaddrinfo",
        "socket.sendto",
        "subprocess.Popen",
        "os.system",
        "os.exec",
        "os.posix_spawn",
    ) or (name == "socket.__new__" and args[1] != socket.AF_UNIX):
        blocked.append(name)
        raise PermissionError(name)


tmp = tempfile.TemporaryDirectory()
root = Path(tmp.name)
for cli in ("codex", "claude"):
    stub = root / cli
    stub.write_text('#!/bin/sh\necho blocked >> "$HOME/attempt"\nexit 126\n')
    stub.chmod(0o700)
os.environ.update(PATH=str(root), HOME=str(root))
sys.addaudithook(guard)

import sqlalchemy as sa, aiosqlite
from ouroboros.persistence import event_store
from ouroboros.orchestrator.execution_event_replay import (
    replay_execution_events_chronologically as replay,
)

event = "execution.ac.attempt_judged"
initial = Path(event_store.__file__).parent / "migrations/scripts/001_initial.sql"
path = root / "events.db"
now = time.perf_counter
start = datetime(2025, 1, 1)


def fixture(n, kind):
    for i in reversed(range(n)):
        ts = start + timedelta(seconds=i // 10, microseconds=max(0, i % 10 - 7))
        whole = kind == "whole" or (kind == "mixed" and i % 2 and i % 10 < 8)
        scope, payload = [
            ("run", "{}"),
            ("child", '{"execution_id":"run"}'),
            ("child", '{"parent_execution_id":"run"}'),
        ][i % 3]
        yield (
            f"{i:08}",
            scope,
            event,
            payload,
            ts.isoformat(" ", timespec="seconds" if whole else "microseconds"),
        )


def seed(n, kind):
    with closing(sqlite3.connect(path)) as db, db:
        db.executescript(initial.read_text())
        db.executemany(
            "INSERT INTO events(id,aggregate_type,aggregate_id,event_type,payload,timestamp) VALUES(?,'execution',?,?,?,?)",
            fixture(n, kind),
        )
        db.execute(
            "INSERT INTO events VALUES('x','execution','other',?,'{}',?,NULL)", (event, str(start))
        )
        db.execute(
            "INSERT INTO events VALUES('y','execution','run','other','{}',?,NULL)", (str(start),)
        )
        db.execute(
            "INSERT INTO events VALUES('z','session','run',?,'{}',?,NULL)", (event, str(start))
        )
    return sorted((datetime.fromisoformat(ts), i) for i, _, _, _, ts in fixture(n, kind))


def stats(xs):
    return [round(sorted(xs)[math.ceil(len(xs) * p) - 1], 3) for p in (0.5, 0.95)]


async def run(n, kind, page):
    keys = seed(n, kind)
    expected = [i for _, i in keys]
    store = event_store.EventStore(f"sqlite+aiosqlite:///{path}", read_only=True)
    await store.initialize()
    engine = store._engine.sync_engine
    captured = {}
    label = ""

    @sa.event.listens_for(engine, "before_cursor_execute")
    def capture(conn, cursor, sql, params, ctx, many):
        if label and "FROM events" in sql:
            captured[label] = (sql, params)

    query = store.query_execution_related_events
    result = dict(n=n, kind=kind, page=page, bytes=path.stat().st_size)
    try:
        t = now()
        got = [
            r.id async for r in replay(store, execution_id="run", event_type=event, page_size=page)
        ]
        result.update(
            replay_ms=round((now() - t) * 1000, 3),
            count=len(got),
            missing=len(set(expected) - set(got)),
            dup=len(got) - len(set(got)),
            exact=got == expected,
        )

        async def fetch(a=None, b=None, limit=50, typed=True, asc=True):
            return [
                r.id
                for r in await query(
                    "run",
                    event if typed else None,
                    limit,
                    chronological=asc,
                    cursor_after=a,
                    cursor_through=b,
                )
            ]

        result["tie"] = await fetch(keys[0], keys[1])
        result["end"] = await fetch(keys[-1], keys[-1])
        result["desc"] = await fetch(asc=False) == expected[::-1][:50]
        if n >= 1000:
            samples = {}
            for label, args in [
                ("latest", (None, None, 1, True, False)),
                ("first", (None, keys[-1])),
                ("deep", (keys[n * 9 // 10], keys[-1])),
                ("untyped", (keys[n * 9 // 10], keys[-1], 50, False)),
            ]:
                ref = await fetch(*args)
                xs = []
                for _ in range(20):
                    t = now()
                    ids = await fetch(*args)
                    xs.append((now() - t) * 1000)
                    assert ids == ref
                samples[label] = dict(ms=stats(xs), raw=[round(x, 4) for x in xs])
            label = ""
            with closing(sqlite3.connect(path)) as db:
                for name, (sql, params) in captured.items():
                    plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + sql, params)]
                    ticks = 0

                    def progress():
                        nonlocal ticks
                        ticks += 1
                        return 0

                    db.set_progress_handler(progress, 100)
                    db.execute(sql, params).fetchall()
                    db.set_progress_handler(None, 0)
                    samples[name].update(sql=sql, args=params, plan=plan, vm100=ticks)
            result["samples"] = samples
            try:
                await fetch(keys[0], asc=False)
            except event_store.PersistenceError as exc:
                assert isinstance(exc.__cause__, ValueError)
            else:
                raise AssertionError("descending cursor accepted")
            loop = asyncio.get_running_loop()
            fired = False

            def cancel():
                nonlocal fired
                if not fired:
                    fired = True
                    loop.call_soon_threadsafe(task.cancel)
                return 0

            @sa.event.listens_for(engine, "before_cursor_execute")
            def arm(conn, cursor, sql, params, ctx, many):
                if "FROM events" in sql and not fired:
                    conn.connection.run_async(lambda raw: raw.set_progress_handler(cancel, 100))

            task = asyncio.create_task(fetch(keys[n // 2], keys[-1]))
            try:
                await task
            except asyncio.CancelledError:
                result["cancel"] = fired
            assert result["cancel"] and await fetch(keys[-1], keys[-1]) == []
            with closing(sqlite3.connect(path)) as db:
                assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        if kind == "current" or sys.argv[1] != "parent":
            assert (
                result["exact"]
                and result["desc"]
                and result["tie"] == expected[1:2]
                and not result["end"]
            )
    finally:
        await store.close()
    result["rss_kib"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return result


if __name__ == "__main__":
    r = asyncio.run(run(int(sys.argv[2]), sys.argv[3], int(sys.argv[4])))
    assert not blocked and not (root / "attempt").exists(), blocked
    print(
        "RESULT",
        json.dumps(
            dict(
                r,
                rev=sys.argv[1],
                python=sys.version.split()[0],
                sqlite=sqlite3.sqlite_version,
                sa=sa.__version__,
                aio=aiosqlite.__version__,
                blocked=blocked,
            )
        ),
    )
