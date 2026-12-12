"""Two local Seed runs sharing a manager, directory and SQLite journal.

Only the agent transport is substituted. The shell waits on stdin before writing.
The embedded manager queues immediately. A reopened reader never owns the worker.
Same-key retries are handler-local. Resume uses the original process-local owner.
No detached relaunch, cross-process deduplication or formal evaluation is implied.
"""

import asyncio
from contextlib import asynccontextmanager
from pathlib import Path
import shutil
import subprocess

import pytest

from ouroboros.mcp.job_manager import JobManager, JobStatus
from ouroboros.mcp.tools import execution_handlers as handlers
from ouroboros.mcp.tools.job_handlers import JobResultHandler
from ouroboros.orchestrator.adapter import AgentMessage
from ouroboros.orchestrator.session import SessionRepository
from ouroboros.persistence.event_store import EventStore

A, B = "amber", "indigo"
IDS = ("job_id", "session_id", "execution_id")


def request(root, name):
    rule = "Append only" if name == A else "Create only"
    return {
        "cwd": str(root),
        "seed_content": f"""goal: Write {name}.txt
constraints: ['{rule} approved for {name}.txt']
acceptance_criteria: ['File {name}.txt exists']
ontology_schema: {{name: File, description: Local text}}
metadata: {{seed_id: seed_{name}, created_at: '2025-01-01T00:00:00Z'}}
orchestrator: {{execution_mode: legacy}}
""",
        "skip_qa": True,
        "auto_evaluate": False,
        "use_worktree": False,
        "idempotency_key": name,
    }


class Gate:
    def __init__(self):
        self.ready = asyncio.Event()
        self.release = asyncio.Event()
        self.calls = 0
        self.late = False


def transport(gates, mode):
    class Local:
        runtime_backend = "codex"
        llm_backend = "test-llm"
        permission_mode = "default"
        _model = "test-model"

        def __init__(self, *, cwd, **kwargs):
            self.working_directory = str(cwd)

        async def execute_task(self, *, prompt, system_prompt, **kwargs):
            text = prompt + system_prompt
            (name,) = [n for n in gates if n + ".txt" in text]
            rule = "Append only" if name == A else "Create only"
            assert f"{rule} approved for {name}.txt" in text
            gate = gates[name]
            gate.calls += 1
            pause = mode == "pause" and name == A and gate.calls == 1
            write = (
                'printf "%s\\n" "$token" >> "$1"'
                if name == A
                else 'set -C; printf "%s\\n" "$token" > "$1"'
            )
            process = await asyncio.create_subprocess_exec(
                "sh",
                "-ec",
                "echo ready; read -r token; " + write,
                "worker",
                name + ".txt",
                cwd=self.working_directory,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
            )
            try:
                assert await process.stdout.readline() == b"ready\n"
                gate.ready.set()
                try:
                    await gate.release.wait()
                except asyncio.CancelledError:
                    if mode != "late" or name != A:
                        raise
                    # The transport returns success after cancellation won.
                    gate.late = True
                if not gate.late and not pause:
                    await process.communicate(f"{name}\n".encode())
                    assert process.returncode == 0
            finally:
                if process.returncode is None:
                    process.kill()
                await process.wait()
            if pause:
                yield AgentMessage(
                    type="result",
                    content="Retry runtime",
                    data={"subtype": "error", "kind": "resume_retry"},
                )
            else:
                yield AgentMessage(
                    type="result", content=f"{name} [TASK_COMPLETE]", data={"subtype": "success"}
                )

    return Local


@asynccontextmanager
async def opened(root):
    store = EventStore(f"sqlite+aiosqlite:///{root / 'events.db'}")
    await store.initialize()
    manager = JobManager(store)
    try:
        yield (
            store,
            manager,
            handlers.StartExecuteSeedHandler(
                event_store=store, job_manager=manager, agent_runtime_backend="codex"
            ),
        )
    finally:
        await manager.drain(grace_seconds=1)
        await store.close()


async def submit(handler, args):
    result = await handler.handle(args)
    assert result.is_ok, result.error
    return result.value.meta


async def terminal(manager, meta):
    cursor = 0
    while True:
        s, changed = await manager.wait_for_change(meta["job_id"], cursor=cursor, timeout_seconds=1)
        if changed:
            assert s.cursor > cursor
            cursor = s.cursor
        if s.is_terminal:
            return s


TERMINALS = {"completed", "cancelled", "failed", "interrupted"}


async def check(store, manager, meta, other, status, name=A):
    snapshot = await terminal(manager, meta)
    assert snapshot.status == status, snapshot
    assert snapshot.links.session_id == meta["session_id"]
    assert snapshot.links.execution_id == meta["execution_id"]
    tracker = (await SessionRepository(store).reconstruct_session(meta["session_id"])).value
    assert tracker.seed_id == f"seed_{name}"
    assert tracker.execution_id == meta["execution_id"]
    result = await JobResultHandler(store, manager).handle({"job_id": meta["job_id"]})
    assert result.is_ok
    assert result.value.meta["job_id"] == meta["job_id"]
    assert result.value.meta["lifecycle_status"] == status.value
    assert result.value.is_error == (status == JobStatus.CANCELLED)
    foreign = B if name == A else A
    for key in IDS:
        events, _ = await store.get_events_after(key.removesuffix("_id"), meta[key])
        assert events
        payload = str((events, result.value))
        for token in (
            other["job_id"],
            other["session_id"],
            other["execution_id"],
            f"seed_{foreign}",
            f"{foreign}.txt",
        ):
            assert token not in payload
        if key == "job_id":
            assert [e.data["status"] for e in events if e.type == "mcp.job.created"] == ["queued"]
            assert [e.type for e in events if e.type in {f"mcp.job.{t}" for t in TERMINALS}] == [
                f"mcp.job.{status.value}"
            ]
    return snapshot


async def redeliver(store, meta):
    # The session CAS accepts one terminal. Ordinary append-only events have no such promise.
    sessions, _ = await store.get_events_after("session", meta["session_id"])
    (terminal_event,) = [
        e for e in sessions if e.type in {f"orchestrator.session.{t}" for t in TERMINALS}
    ]
    executions, _ = await store.get_events_after("execution", meta["execution_id"])
    (final,) = [
        e for e in executions if e.type == "execution.terminal" and e.data["status"] in TERMINALS
    ]
    assert final.data["session_id"] == meta["session_id"]
    assert terminal_event.type == f"orchestrator.session.{final.data['status']}"
    assert await store.append(terminal_event) is False
    replay, _ = await store.get_events_after("session", meta["session_id"])
    assert [e.id for e in replay] == [e.id for e in sessions]


@pytest.mark.parametrize("mode", ["normal", "cancel", "late", "pause"])
async def test_isolation(tmp_path: Path, monkeypatch, mode):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("OUROBOROS_CHECK_PACKAGE", "off")
    # Only local fixture tools are discoverable, even on a configured developer machine.
    tools = tmp_path / "tools"
    tools.mkdir()
    for command in ("sh", "git"):
        path = shutil.which(command)
        if path is None:
            pytest.skip(f"requires {command}")
        (tools / command).symlink_to(path)
    monkeypatch.setenv("PATH", str(tools))
    cancelling = mode in ("cancel", "late")
    root = tmp_path / "project"
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    gates = {n: Gate() for n in (A, B)}
    monkeypatch.setattr(handlers, "create_agent_runtime", transport(gates, mode))
    async with asyncio.timeout(30):
        async with opened(tmp_path) as (store, manager, handler):
            a, replay, b = await asyncio.gather(
                *(submit(handler, request(root, n)) for n in (A, A, B))
            )
            for key in IDS:
                assert a[key] == replay[key] != b[key]
            await asyncio.gather(*(g.ready.wait() for g in gates.values()))
            async with opened(tmp_path) as (_, reader, _handler):
                for m in (a, b):
                    assert (await reader.get_snapshot(m["job_id"])).status == JobStatus.RUNNING
                pending = await reader.get_snapshot(b["job_id"])
                await manager.update_status(a["job_id"], JobStatus.RUNNING, "amber.txt ready")
                unchanged, changed = await reader.wait_for_change(
                    b["job_id"], cursor=pending.cursor, timeout_seconds=0
                )
                assert not changed
                assert unchanged.status == JobStatus.RUNNING
                assert unchanged.cursor == pending.cursor
            if cancelling:
                await manager.cancel_job(a["job_id"])
                assert gates[A].late == (mode == "late")
            gates[B].release.set()
            await check(store, manager, b, a, JobStatus.COMPLETED, B)
            assert (root / "indigo.txt").read_text() == "indigo\n"
            assert not (root / "amber.txt").exists()
            gates[A].release.set()
            expected = JobStatus.CANCELLED if cancelling else JobStatus.COMPLETED
            first = await check(store, manager, a, b, expected)
            retry = await submit(handler, request(root, A))
            assert all(retry[key] == a[key] for key in IDS)
            if mode == "pause":
                assert first.result_meta["status"] == "paused"
            assert gates[A].calls == gates[B].calls == 1
            async with opened(tmp_path) as (journal, reader, _):
                await check(journal, reader, a, b, expected)
                await check(journal, reader, b, a, JobStatus.COMPLETED, B)
                tracker = await SessionRepository(journal).reconstruct_session(a["session_id"])
                # A late success can win the session CAS independently of job cancellation.
                if mode == "late":
                    assert tracker.value.status.value in {"completed", "cancelled"}
                else:
                    assert tracker.value.status.value == (
                        "paused" if mode == "pause" else expected.value
                    )
            # The live process-local owner alone can resume this paused session.
            args = dict(request(root, A), session_id=a["session_id"], idempotency_key="resume")
            if mode == "pause":
                resumed = await submit(handler, args)
                assert resumed["job_id"] != a["job_id"]
                assert resumed["execution_id"] == a["execution_id"]
                assert resumed["session_id"] == a["session_id"]
                await check(store, manager, resumed, b, JobStatus.COMPLETED)
                assert gates[A].calls == 2
            else:
                denied = await handler.handle(args)
                assert denied.is_err
                assert "cannot be resumed" in str(denied.error)
            assert gates[B].calls == 1
            assert (root / "indigo.txt").read_text() == "indigo\n"
            if cancelling:
                assert not (root / "amber.txt").exists()
            else:
                assert (root / "amber.txt").read_text() == "amber\n"

        async with opened(tmp_path) as (journal, reader, _):
            await redeliver(journal, a)
            await redeliver(journal, b)
            await check(journal, reader, a, b, expected)
            await check(journal, reader, b, a, JobStatus.COMPLETED, B)
            if mode == "pause":
                await check(journal, reader, resumed, b, JobStatus.COMPLETED)
            assert gates[A].calls == (2 if mode == "pause" else 1)
            assert gates[B].calls == 1
