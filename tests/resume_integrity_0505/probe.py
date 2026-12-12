"""Offline restart probe. Run with python tests/resume_integrity_0505/probe.py."""

import argparse
import asyncio
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from unittest.mock import MagicMock

HERE = Path(__file__).resolve()


def parent(strict, kill_writer):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        commands = root / "bin"
        commands.mkdir()
        git = shutil.which("git")
        assert git
        (commands / "git").symlink_to(git)
        for name in ("codex", "claude", "gemini", "opencode", "ollama"):
            stub = commands / name
            stub.write_text('#!/bin/sh\necho "$0" >> "$HOME/blocked"\nexit 126\n')
            stub.chmod(0o755)
        for phase in ("write", "read"):
            cwd = root / phase / "project"
            cwd.mkdir(parents=True)
            subprocess.run([git, "init", "-q", str(cwd)], check=True)
            command = [sys.executable, str(HERE), phase]
            env = {
                "STOP_AT_FINAL": str(int(kill_writer)),
                "PATH": str(commands),
                "HOME": tmp,
                "PYTHONPATH": os.pathsep.join(map(str, (HERE.parents[2] / "src", HERE.parents[2]))),
                "CHECK_PROGRESS": str(int(strict)),
            }
            if kill_writer and phase == "write":
                with subprocess.Popen(command, cwd=cwd, env=env) as writer:
                    deadline = time.monotonic() + 90
                    try:
                        while not (root / "ready").exists():
                            assert writer.poll() is None and time.monotonic() < deadline
                            time.sleep(0.02)
                    finally:
                        if writer.poll() is None:
                            writer.kill()
                        writer.wait(timeout=10)
                    assert writer.returncode == -signal.SIGKILL
                    print("writer killed after final checkpoint", flush=True)
            else:
                subprocess.run(command, cwd=cwd, env=env, check=True, timeout=90)
            assert not (root / "blocked").exists()


async def child(write):
    root = Path.home()
    assert Path.cwd() == root / ("write" if write else "read") / "project"

    def deny(event, args):
        if (
            event == "subprocess.Popen"
            and args[0] in ("/usr/bin/bash", "/bin/bash")
            and args[1][1:] == ["-c", '[[ -n "${BASH_VERSION:-}" ]] || exit 96; exit 37']
        ):
            return
        if (
            event == "subprocess.Popen"
            and args[0] == "git"
            and set(args[1]) & {"--version", "rev-parse", "worktree", "ls-files"}
        ):
            return
        if event in ("socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system"):
            (root / "blocked").write_text(event)
            raise PermissionError(event)

    sys.addaudithook(deny)

    from ouroboros.core.seed import OntologySchema, Seed, SeedMetadata
    from ouroboros.orchestrator.adapter import FULL_CAPABILITIES, AgentMessage
    from ouroboros.orchestrator.dependency_analyzer import ACNode, DependencyGraph
    from ouroboros.orchestrator.parallel_executor import ACExecutionResult, ParallelACExecutor
    from ouroboros.orchestrator.runner import OrchestratorRunner
    from ouroboros.orchestrator.session import SessionRepository, SessionStatus
    from ouroboros.persistence.checkpoint import CheckpointData, CheckpointStore
    from ouroboros.persistence.event_store import EventStore

    if not write:
        from tests.unit.orchestrator.test_worker_runtime import TestForkFromHostSession

        transport = TestForkFromHostSession()
        await transport.test_fork_session_handle_spawns_fork_not_resume()
        await transport.test_plain_handle_still_resumes_our_own_session()
        print("fake transport fork and resume controls passed")

    class Runtime:
        runtime_backend = "codex_cli"
        llm_backend = "test"
        permission_mode = "bypassPermissions"
        capabilities = FULL_CAPABILITIES
        working_directory = str(Path.cwd())
        _model = "test-model"
        calls = 0
        succeed = False

        async def execute_task(self, **kwargs):
            self.calls += 1
            if self.succeed:
                yield AgentMessage(type="result", content="done", data={"subtype": "success"})
                return
            yield AgentMessage(
                type="result",
                content="Usage limit reached. Please try again in 5 hours.",
                data={"subtype": "error", "error_type": "CodexCliError"},
            )

    class Worker(ParallelACExecutor):
        async def _execute_single_ac(self, **kwargs):
            index = kwargs["ac_index"]
            effects.append(index)
            return ACExecutionResult(
                ac_index=index, ac_content=kwargs["ac_content"], success=True, final_message="done"
            )

    class Barrier(CheckpointStore):
        def save(self, checkpoint):
            result = super().save(checkpoint)
            if write and result.is_ok and checkpoint.state["completed_levels"] == stop:
                if key == "final" and os.environ["STOP_AT_FINAL"] == "1":
                    assert effects == [0, 1]
                    (root / "ready").touch()
                    signal.pause()
                raise asyncio.CancelledError
            return result

    def seed(key):
        return Seed(
            goal="Build " + key,
            acceptance_criteria=("write A", "write B"),
            ontology_schema=OntologySchema(name="Project", description="Synthetic project"),
            metadata=SeedMetadata(seed_id="seed-" + key, created_at="2026-01-01T00:00:00Z"),
        )

    db = EventStore(f"sqlite+aiosqlite:///{root / 'events.db'}")
    await db.initialize()
    repo = SessionRepository(db)
    runtime = Runtime()
    runner = OrchestratorRunner(runtime, db, MagicMock())
    try:
        for key in ("paused", "other", "legacy", "completed", "cancelled"):
            sid, eid = "session-" + key, "execution-" + key
            original = seed(key)
            if write:
                if key in ("paused", "other"):
                    prepared = await runner.prepare_session(
                        original, execution_id=eid, session_id=sid
                    )
                    assert prepared.is_ok, prepared.error.details
                    await runner.execute_precreated_session(
                        seed=original, tracker=prepared.value, parallel=False
                    )
                else:
                    assert (
                        await repo.create_session(
                            execution_id=eid, seed_id=original.metadata.seed_id, session_id=sid
                        )
                    ).is_ok
                    if key == "completed":
                        await repo.mark_completed(sid)
                    if key == "cancelled":
                        await repo.mark_cancelled(sid, "stop")
            tracker = (await repo.reconstruct_session(sid)).value
            assert (tracker.session_id, tracker.execution_id, tracker.seed_id) == (
                sid,
                eid,
                original.metadata.seed_id,
            )
            expected = {
                "paused": SessionStatus.PAUSED,
                "other": SessionStatus.PAUSED,
                "legacy": SessionStatus.RUNNING,
                "completed": SessionStatus.COMPLETED,
                "cancelled": SessionStatus.CANCELLED,
            }[key]
            assert tracker.status == expected, tracker.status
            if not write:
                result = await runner.resume_session(
                    sid, seed("paused") if key == "other" else original
                )
                assert result.is_err and runtime.calls == 0
                after = (await repo.reconstruct_session(sid)).value
                if key in ("completed", "cancelled"):
                    assert after.status == expected
                else:
                    assert (
                        result.error.details["resume_blocked"] == "process_local_resume_unavailable"
                    )
                    assert after.status == SessionStatus.FAILED
                print(key, expected, after.status, runtime.calls, flush=True)
        assert runtime.calls == (2 if write else 0)
        if write:
            live = Runtime()
            owner = OrchestratorRunner(live, db, MagicMock())
            control = seed("live")
            prepared = await owner.prepare_session(
                control, execution_id="execution-live", session_id="session-live"
            )
            await owner.execute_precreated_session(
                seed=control, tracker=prepared.value, parallel=False
            )
            assert (
                await repo.reconstruct_session("session-live")
            ).value.status == SessionStatus.PAUSED
            live.succeed = True
            resumed = await owner.resume_session("session-live", control)
            assert resumed.is_ok and resumed.value.success and live.calls == 2, resumed
            assert (
                await repo.reconstruct_session("session-live")
            ).value.status == SessionStatus.COMPLETED
            print("live owner resumed", flush=True)
        anomalies = []
        store = Barrier(root / "checkpoints")
        store.initialize()
        for key in (
            "mid",
            "legacy_fields",
            "workspace",
            "seed",
            "changed_goal",
            "execution",
            "session",
            "incomplete",
            "replanned",
            "final",
        ):
            stop = 2 if key == "final" else 1
            effects = []
            sid, eid = "parallel-" + key, "exec-" + key
            project = root / "write" / "project"
            current = seed(key)
            if not write:
                cp = store.load(sid).value
                events = await db.query_events(
                    aggregate_id=sid,
                    event_type="execution.decomposition.level_completed",
                    aggregate_type="execution",
                )
                assert sorted((e.data["level"], e.data["successful"]) for e in events) == [
                    (i, 1) for i in range(stop)
                ]
                assert (
                    cp.state["completed_levels"] == stop
                    and cp.state["ac_statuses"]["0"] == "completed"
                )
                if key == "workspace":
                    project = Path.cwd()
                if key == "seed":
                    current = seed("alternate")
                if key == "changed_goal":
                    current = current.model_copy(update={"goal": "Different goal"})
                if key == "execution":
                    eid += "-new"
                if key == "session":
                    sid += "-new"
                if key in ("incomplete", "legacy_fields"):
                    state = dict(cp.state)
                    del state["completed_levels" if key == "incomplete" else "ac_outcomes"]
                    assert store.save(CheckpointData.create(cp.seed_id, cp.phase, state)).is_ok
            graph = DependencyGraph(
                nodes=tuple(
                    ACNode(index=i, content=content, depends_on=(0,) if i else ())
                    for i, content in enumerate(current.acceptance_criteria)
                ),
                execution_levels=((0,), (1,)),
            )
            if key == "replanned" and not write:
                graph = DependencyGraph(
                    nodes=(
                        ACNode(index=0, content="write A", depends_on=(1,)),
                        ACNode(index=1, content="write B", depends_on=()),
                    ),
                    execution_levels=((1,), (0,)),
                )
            executor = Worker(
                runtime,
                db,
                MagicMock(),
                enable_decomposition=False,
                checkpoint_store=store,
                task_cwd=str(project),
                run_verify_commands=False,
            )
            try:
                result = await executor.execute_parallel(
                    seed=current,
                    execution_plan=graph.to_execution_plan(),
                    session_id=sid,
                    execution_id=eid,
                    tools=[],
                    system_prompt="offline",
                )
            except asyncio.CancelledError:
                assert write and effects == list(range(stop))
                print("committed", key, effects, flush=True)
            else:
                print(
                    "outcomes",
                    key,
                    effects,
                    [(r.ac_index, r.success) for r in result.results],
                    flush=True,
                )
                assert not write
                if key in ("incomplete", "replanned") and 0 in effects:
                    anomalies.append(f"{key} repeated AC 0 with dispatches {effects}")
                if os.environ["CHECK_PROGRESS"] == "1" and key in ("incomplete", "replanned"):
                    continue
                if key == "replanned":
                    assert effects == [0] and result.success_count == 1
                    assert {r.ac_index: r.success for r in result.results} == {0: True, 1: False}
                    continue
                assert result.success_count == 2, result

                assert effects == {"mid": [1], "final": [], "legacy_fields": [1]}.get(key, [0, 1])
        assert runtime.calls == (2 if write else 0)
        if os.environ["CHECK_PROGRESS"] == "1":
            assert not anomalies, anomalies
    finally:
        await db.close()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions must be enabled")
    if sys.argv[1:] in (["write"], ["read"]):
        asyncio.run(child(sys.argv[1] == "write"))
    else:
        parser = argparse.ArgumentParser()
        parser.add_argument("--check-progress", action="store_true")
        parser.add_argument("--kill-writer", action="store_true")
        args = parser.parse_args()
        parent(args.check_progress, args.kill_writer)
