"""Observe SQLite visibility on both sides of the real driver commit."""

import asyncio
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
import sqlite3
import sys
from unittest.mock import patch

from aiosqlite import Connection
import pytest
from sqlalchemy import event

from ouroboros.core.errors import PersistenceError
from ouroboros.events.base import BaseEvent
from ouroboros.mcp.job_snapshot import JobStatus, fold_job_events
from ouroboros.persistence.checkpoint import CheckpointStore
from ouroboros.persistence.event_store import EventStore
from ouroboros.persistence.uow import UnitOfWork


def _event(status: str, second: int, job: str = "target") -> BaseEvent:
    return BaseEvent(
        id=f"{job}-{status}",
        type="mcp.job.created" if not second else f"mcp.job.{status}",
        aggregate_type="job",
        aggregate_id=job,
        timestamp=datetime(2026, 1, 1, 0, 0, second, tzinfo=UTC),
        data={"status": status, "links": {"execution_id": job}},
    )


def _batch(store: EventStore, path: Path) -> UnitOfWork:
    uow = UnitOfWork(store, CheckpointStore(path.parent / "checkpoints"))
    uow.add_events([_event("running", 1), _event("completed", 2)])
    return uow


async def _seed(path: Path) -> EventStore:
    store = EventStore(f"sqlite+aiosqlite:///{path}")
    await store.initialize()
    await store.append_batch([_event("queued", 0), _event("queued", 0, "neighbor")])
    return store


async def _check(path: Path, committed: bool) -> None:
    reader = EventStore(f"sqlite+aiosqlite:///{path}", read_only=True)
    await reader.initialize()
    try:
        first, cursor = await reader.get_events_after("job", "target", limit=1)
        tail, end = await reader.get_events_after("job", "target", cursor)
        assert [row.id for row in tail] == (
            ["target-running", "target-completed"] if committed else []
        )
        prior = fold_job_events(None, first, cursor=cursor)
        resumed = fold_job_events(prior, tail, cursor=end).to_snapshot("target")
        full = await reader.replay("job", "target")
        assert resumed == fold_job_events(None, full, cursor=end).to_snapshot("target")
        assert resumed.status == (JobStatus.COMPLETED if committed else JobStatus.QUEUED)
        assert resumed.links.execution_id == "target"
        assert [row.id for row in await reader.replay("job", "neighbor")] == ["neighbor-queued"]
    finally:
        await reader.close()


async def _child(path: Path, side: str) -> None:
    store = EventStore(f"sqlite+aiosqlite:///{path}")
    await store.initialize(create_schema=False)
    commit = Connection.commit

    async def barrier(driver: Connection) -> None:
        assert driver.in_transaction
        if side == "after":
            await commit(driver)
        print("barrier", flush=True)
        await asyncio.Event().wait()

    with patch.object(Connection, "commit", barrier):
        await _batch(store, path).commit()
    raise AssertionError("commit returned before termination")


@pytest.mark.parametrize("side", ["before", "after"])
async def test_process_interruption(tmp_path: Path, side: str) -> None:
    path = tmp_path / "jobs.db"
    store = await _seed(path)
    await store.close()
    process = await asyncio.create_subprocess_exec(
        sys.executable, __file__, str(path), side, stdout=asyncio.subprocess.PIPE
    )
    try:
        assert process.stdout is not None
        assert await asyncio.wait_for(process.stdout.readline(), 30) == b"barrier\n"
        await _check(path, side == "after")
    finally:
        if process.returncode is None:
            process.kill()
        await asyncio.wait_for(process.wait(), 10)
    await _check(path, side == "after")


@pytest.mark.parametrize("fail", [False, True])
async def test_cancel_at_commit(tmp_path: Path, fail: bool) -> None:
    path = tmp_path / "jobs.db"
    store = await _seed(path)
    reached, release = asyncio.Event(), asyncio.Event()
    commit = Connection.commit

    async def barrier(driver: Connection) -> None:
        if not driver.in_transaction:
            return await commit(driver)
        reached.set()
        await release.wait()
        if fail:
            raise sqlite3.OperationalError("injected commit failure")
        await commit(driver)

    try:
        with patch.object(Connection, "commit", barrier):
            task = asyncio.create_task(_batch(store, path).commit())
            try:
                await asyncio.wait_for(reached.wait(), 5)
                task.cancel()
                await asyncio.sleep(0)
                assert not task.done()
                await _check(path, False)
            finally:
                release.set()
            with pytest.raises(asyncio.CancelledError) as caught:
                await asyncio.wait_for(task, 5)
            if fail:
                assert "injected commit failure" in str(caught.value.__cause__)
    finally:
        await store.close()
    await _check(path, not fail)


async def test_batch_errors_and_retry(tmp_path: Path) -> None:
    path = tmp_path / "jobs.db"
    store = await _seed(path)
    try:
        duplicate = _batch(store, path)
        duplicate.add_event(_event("queued", 0))
        failure = await duplicate.commit()
        assert failure.is_err and isinstance(failure.error, PersistenceError)
        assert "UNIQUE constraint failed" in str(failure.error)
        assert duplicate.pending_event_count == 3
        duplicate.rollback()
        assert not duplicate.has_pending_events()
        await _check(path, False)

        assert store._engine is not None

        @event.listens_for(store._engine.sync_engine, "checkout")
        def short_lock_wait(connection, *_):
            cursor = connection.cursor()
            cursor.execute("PRAGMA busy_timeout=10")
            cursor.close()

        pending = _batch(store, path)
        with closing(sqlite3.connect(path)) as blocker:
            blocker.execute("BEGIN IMMEDIATE")
            result = await pending.commit()
            assert result.is_err and "database is locked" in str(result.error)
            assert pending.pending_event_count == 2
            await _check(path, False)
            blocker.rollback()
        assert (await pending.commit()).is_ok
        assert not pending.has_pending_events()
    finally:
        await store.close()
    await _check(path, True)


async def test_deadline_setup_failure_does_not_interrupt_next_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = await _seed(tmp_path / "jobs.db")
    execute = Connection.execute

    async def fail_setup(driver, sql, *args, **kwargs):
        cursor = await execute(driver, sql, *args, **kwargs)
        if sql.startswith("PRAGMA busy_timeout=") and not sql.endswith("=30000"):
            await cursor.close()
            raise RuntimeError("injected setup failure")
        return cursor

    try:
        # Enough VM instructions to trip a leaked progress handler.
        await store.append_batch(
            [_event("running", 1).model_copy(update={"id": str(i)}) for i in range(200)]
        )
        with monkeypatch.context() as context:
            context.setattr(Connection, "execute", fail_setup)
            with pytest.raises(PersistenceError, match="injected setup failure"):
                await store.append_durable(_event("completed", 2), timeout=0.2)
        await asyncio.sleep(0.2)
        assert len(await store.replay("job", "target")) == 201
        assert store._engine is not None
        async with store._engine.connect() as connection:
            assert (await connection.exec_driver_sql("PRAGMA busy_timeout")).scalar() == 30000
    finally:
        await store.close()


if __name__ == "__main__":
    asyncio.run(_child(Path(sys.argv[1]), sys.argv[2]))
