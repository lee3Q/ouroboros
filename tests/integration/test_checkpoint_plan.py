"""Offline checkpoint restart with a real worker and a recording adapter."""

import asyncio
from pathlib import Path
import shutil
import subprocess
import sys
from unittest.mock import MagicMock

import pytest

HERE = Path(__file__).resolve()
INVALID = (
    "incomplete",
    "replanned",
    "dependencies",
    "old_plan",
    "zero",
    "boolean",
    "count",
    "statuses",
    "outcomes",
    "failures",
    "evidence",
)
CONTROLS = {
    "mid": [0, 1],
    "final": [0, 1],
    "revalidate": [0, 1],
    "legacy_fields": [0, 1],
    "seed": [0, 0, 1],
}


@pytest.mark.parametrize("mode", ["worker", "adapter"])
def test_checkpoint_restart(tmp_path, mode):
    commands = tmp_path / "bin"
    commands.mkdir()
    git = shutil.which("git")
    assert git
    (commands / "git").symlink_to(git)
    for name in ("codex", "claude", "gemini", "opencode", "ollama"):
        stub = commands / name
        stub.write_text('#!/bin/sh\necho "$0" >> "$HOME/blocked"\nexit 126\n')
        stub.chmod(0o755)
    failures = []
    for phase in ("write", "read"):
        subprocess.run(
            [sys.executable, str(HERE), phase, mode],
            check=True,
            cwd=tmp_path,
            env={
                "HOME": str(tmp_path),
                "PATH": str(commands),
                "PYTHONPATH": str(HERE.parents[2] / "src"),
            },
            timeout=90,
        )
    for key, expected in (CONTROLS | {key: [0] for key in INVALID}).items():
        for kind in ("worker", "adapter") if mode == "adapter" else ("worker",):
            actual = list(map(int, (tmp_path / f"{key}.{kind}").read_text().split()))
            print(key, kind, actual)
            if actual != expected:
                failures.append((key, kind, actual))
    assert not failures, failures
    assert (tmp_path / "rejections").read_text().splitlines() == list(INVALID)
    assert not (tmp_path / "blocked").exists()


async def child(write):
    root = Path.home()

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
    from ouroboros.events.base import BaseEvent
    from ouroboros.orchestrator.adapter import FULL_CAPABILITIES, AgentMessage
    from ouroboros.orchestrator.dependency_analyzer import ACNode, DependencyGraph
    from ouroboros.orchestrator.parallel_executor import ACExecutionResult, ParallelACExecutor
    from ouroboros.persistence.checkpoint import CheckpointData, CheckpointStore
    from ouroboros.persistence.event_store import EventStore

    def record(kind):
        with (root / f"{key}.{kind}").open("a") as log:
            print(index, file=log)

    class Runtime:
        runtime_backend = "codex_cli"
        llm_backend = "test"
        permission_mode = "bypassPermissions"
        capabilities = FULL_CAPABILITIES
        working_directory = str(Path.cwd())
        _model = "test-model"

        async def execute_task(self, **kwargs):
            record("adapter")
            yield AgentMessage(type="result", content="done", data={"subtype": "success"})

    class Worker(ParallelACExecutor):
        async def _execute_single_ac(self, **kwargs):
            nonlocal index
            index = kwargs["ac_index"]
            record("worker")
            if sys.argv[2] == "worker":
                return ACExecutionResult(
                    ac_index=index,
                    ac_content=kwargs["ac_content"],
                    success=True,
                    final_message="done",
                )
            return await super()._execute_single_ac(**kwargs)

    class Barrier(CheckpointStore):
        def save(self, checkpoint):
            result = super().save(checkpoint)
            if write and result.is_ok and checkpoint.state["completed_levels"] == stop:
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
    runtime = Runtime()
    index = None
    try:
        store = Barrier(root / "checkpoints")
        store.initialize()
        for key in (*CONTROLS, *INVALID):
            stop = 2 if key in ("final", "revalidate") else 1
            sid, eid = "parallel-" + key, "exec-" + key
            project = root / "project"
            project.mkdir(exist_ok=True)
            current = seed(key)
            if not write:
                cp = store.load(sid).value
                assert cp.validate_integrity().is_ok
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
                assert all(isinstance(e, BaseEvent) for e in events)
                if key == "seed":
                    current = seed("alternate")
                    # A real worker also binds its durable capsule to the execution.
                    if sys.argv[2] == "adapter":
                        eid += "-new"
                mutations = {
                    "revalidate": {"post_coordinator_revalidation_required": True},
                    "zero": {"completed_levels": 0},
                    "boolean": {"completed_levels": True},
                    "count": {"completed_count": 0},
                    "statuses": {"ac_statuses": {"0": "pending", "1": "completed"}},
                    "outcomes": {"ac_outcomes": {"1": "succeeded"}},
                    "failures": {"failed_indices": [1]},
                    "evidence": {"result_retry_attempts": {"1": 0}},
                }
                omit = {
                    "incomplete": "completed_levels",
                    "legacy_fields": "ac_outcomes",
                    "old_plan": "plan_fingerprint",
                }
                if key in omit or key in mutations:
                    state = dict(cp.state)
                    if key in omit:
                        state.pop(omit[key], None)
                    else:
                        state.update(mutations[key])
                    assert store.save(CheckpointData.create(cp.seed_id, cp.phase, state)).is_ok
            graph = DependencyGraph(
                nodes=tuple(
                    ACNode(
                        index=i,
                        content=content,
                        depends_on=(0,) if i and (write or key != "dependencies") else (),
                    )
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
            before = store.load(sid).value if not write else None
            if not write:
                assert before.validate_integrity().is_ok
                if key in INVALID:
                    prior_events = await db.query_events(
                        aggregate_id=sid, aggregate_type="execution"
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
                assert write
            except RuntimeError as exc:
                assert not write and "invalid checkpoint" in str(exc)
                with (root / "rejections").open("a") as log:
                    print(key, file=log)
                assert key in INVALID
                assert store.load(sid).value == before
                assert (
                    await db.query_events(aggregate_id=sid, aggregate_type="execution")
                    == prior_events
                )
            else:
                assert not write
                print(key, [(r.ac_index, r.success) for r in result.results], flush=True)
                if key in CONTROLS:
                    assert result.success_count == 2
                if key == "revalidate":
                    final = store.load(sid).value.state
                    assert final["post_coordinator_revalidated"]
                    assert final.get("plan_fingerprint") == before.state.get("plan_fingerprint")
                    assert final["revalidated_ac_outcomes"] == {"0": "succeeded", "1": "succeeded"}

    finally:
        await db.close()


def test_legacy_zero_and_terminal_failures():
    from ouroboros.orchestrator.parallel_checkpoint import CheckpointPlan

    plan = CheckpointPlan(((0, (0,), ((0,),), ()), (1, (1,), ((1,),), (0,))), ((), (0,)))
    assert plan.restore_progress({"completed_levels": 0}) == 0
    with pytest.raises(RuntimeError, match="invalid checkpoint"):
        plan.restore_progress({})
    assert (
        plan.restore_progress(
            {
                "plan_fingerprint": plan.fingerprint,
                "completed_levels": 2,
                "completed_count": 0,
                "ac_statuses": {"0": "failed", "1": "skipped"},
                "ac_outcomes": {"0": "failed", "1": "blocked"},
                "failed_indices": [0],
                "blocked_indices": [1],
            }
        )
        == 2
    )


if __name__ == "__main__":
    asyncio.run(child(sys.argv[1] == "write"))
