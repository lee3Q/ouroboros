"""Independent observations. No model calls or product source replacements."""

import asyncio
import hashlib
import json
import os
from pathlib import Path
import subprocess as sp
import sys
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import yaml
from ouroboros.mcp.tools.job_handlers import JobResultHandler
from ouroboros.mcp.server.adapter import MCPServerAdapter

if sys.argv[1:] == ["serve"]:
    server = MCPServerAdapter()
    server.register_tool(JobResultHandler())
    asyncio.run(server.serve())
    sys.exit()

from mcp.client.session import ClientSession
from mcp.client.stdio import stdio_client, StdioServerParameters
from ouroboros.auto.adapters import load_seed, save_seed
from ouroboros.bigbang.interview import InterviewState, InterviewRound, InterviewStatus
from ouroboros.core.seed import Seed
from ouroboros.core.types import Result
from ouroboros.evaluation.mechanical import MechanicalConfig
from ouroboros.evaluation import EvaluationContext, EvaluationPipeline, PipelineConfig
from tests.unit.evaluation.test_mechanical import _UnexpectedLLMAdapter
from ouroboros.mcp.job_manager import JobManager
from ouroboros.mcp.tools.approval_manifest import (
    ApprovalManifest,
    approved_seed,
    digest,
)
from ouroboros.mcp.tools.authoring_handlers import GenerateSeedHandler
from ouroboros.mcp.tools.execution_handlers import StartExecuteSeedHandler
from ouroboros.mcp.types import MCPToolResult
from ouroboros.orchestrator import runtime_factory, playtest
from ouroboros.orchestrator.runner import build_system_prompt, build_task_prompt
from ouroboros.persistence.event_store import EventStore
from tests.unit.execution.test_integration_contract_integrity import exercise
from tests.unit.mcp.tools.test_run_evaluate_chaining import _SuccessfulExecuteHandler

f = json.loads(Path(__file__).with_name("fixture.json").read_text())
root = Path.home()
goal, ac, view, rule, old = [
    f[k] for k in ("goal", "criteria", "experience", "rule", "withdrawn")
]
nel = "Keep A\x85B verbatim."


def contract(rows):
    return (
        "Goal\n"
        + goal
        + "\n\nConstraints\n- "
        + "\n- ".join(rows)
        + "\n\nAcceptance criteria\n- "
        + "\n- ".join(ac)
        + "\n\nExpected experience\n- "
        + view
    )


def cases():
    yield "withdraw", [rule]
    yield "restore", [rule, old]
    yield "nel", [rule, nel]
    for n in (3999, 4000, 4001, 31999, 32000, 32001):
        rows = [] if n < 5000 else [str(i) + "한" * 3999 for i in range(7)]
        size = n if not rows else n - len(contract(rows + [""]))
        rows.append("🙂" * (size - len(rule) - 1) + " " + rule)
        assert (len(contract(rows)) if n > 5000 else len(rows[0])) == n
        yield str(n), rows


async def generate(name, rows):
    turns = [old, "Withdraw the Notice prefix."] + ([old] if name == "restore" else [])
    state = InterviewState(
        interview_id=name,
        status=InterviewStatus.COMPLETED,
        ambiguity_score=0.04,
        initial_context=goal,
        rounds=[
            InterviewRound(round_number=i, question="Review?", user_response=x)
            for i, x in enumerate(turns, 1)
        ],
    )
    path = root / f"interview_{name}.json"
    path.write_text(state.model_dump_json())
    entries = []

    def add(key, kind, text, decision="approve", slot=None):
        entries.append(
            dict(
                source_id=key if decision == "archive" else "host." + key,
                slot=slot or key,
                kind=kind,
                text=text,
                decision=decision,
            )
        )

    add("initial", "history", goal, "archive")
    for i, x in enumerate(turns, 1):
        add(f"round.{i}", "history", x, "archive")
    add("goal", "goal", goal)
    for i, x in enumerate(ac):
        add(f"ac{i}", "criterion", x)
    add("view", "experience", view)
    add("past", "constraint", old, "withdraw", "prefix")
    for i, x in enumerate(rows):
        add(f"rule{i}", "constraint", x, slot="prefix" if x == old else None)
    sheet = dict(
        version="v1",
        snapshot=digest(state),
        entries=entries,
        approved_constraint_count=len(rows),
        human_decision="approve_complete",
    )
    model = ApprovalManifest.model_validate(sheet)
    before = approved_seed(model, state)
    assert before.constraints == before.sourced_scope.constraints == tuple(rows)
    assert load_seed(save_seed(before, seeds_dir=root / "direct")) == before
    handler = GenerateSeedHandler(
        data_dir=root, seed_generator=Mock(), agent_runtime_backend="codex"
    )

    async def call(obj):
        return await handler.handle(
            dict(
                session_id=name,
                approval_manifest=obj,
                client_gates=["seed_ready_acceptance_guard", "restate_goal_approved"],
            )
        )

    if name == "withdraw":
        for change in [
            dict(snapshot="0" * 64),
            dict(human_decision="pending"),
            dict(approved_constraint_count=0),
        ]:
            held = await call(sheet | change)
            assert held.is_err and held.error.error_code == "approval_required"
        attested = sheet | {
            "entries": entries
            + [
                dict(
                    source_id="host.additional",
                    slot="extra",
                    kind="constraint",
                    text="Include a footer.",
                    decision="approve",
                )
            ],
            "approved_constraint_count": 2,
        }
        extra = await call(attested)
        assert extra.is_ok and "Include a footer." in extra.value.content[0].text
    result = await call(sheet)
    assert result.is_ok and result.value.meta["approval_digest"] == digest(model)
    raw = result.value.content[0].text.split("--- Seed YAML ---\n")[1]
    seed = Seed.from_dict(yaml.safe_load(raw))
    saved = Path(save_seed(seed, seeds_dir=root / "response"))
    assert load_seed(saved) == seed
    assert seed.constraints == seed.sourced_scope.constraints
    print(
        "WIRE",
        name,
        seed.constraints == tuple(rows),
        repr(seed.constraints[-1][-55:]),
        flush=True,
    )
    return saved.read_text(), seed


def emit(row):
    print("I3=" + json.dumps(row, sort_keys=True), flush=True)


async def stage(w, args, seed):
    cov = (sys.executable, "-m", "coverage")
    sp.run(
        [*cov, "run", "tasks.py"], cwd=w, check=True, capture_output=True, timeout=10
    )
    config = MechanicalConfig(working_dir=w, coverage_command=(*cov, "report"))
    pipeline = EvaluationPipeline(
        llm_adapter=_UnexpectedLLMAdapter(),
        config=PipelineConfig(
            stage2_enabled=False, stage3_enabled=False, mechanical=config
        ),
    )
    result = await pipeline.evaluate(
        EvaluationContext(
            execution_id="tasks",
            seed_id=seed.metadata.seed_id,
            current_ac="\n".join(args["acceptance_criteria"]),
            artifact=args["artifact"],
        )
    )
    assert result.is_ok and result.value.stage1_result.coverage_score == 1.0
    return result.value.final_approved


async def job(name, raw, seed, jobs, store):
    w = root / name
    w.mkdir()
    path = w / "tasks.py"
    trace = []
    queue = []
    snapshots = []

    def observe(prompt):
        assert all(x in prompt for x in seed.constraints), (name, len(trace))
        assert (old in prompt) == (name == "restore")

    def write(prompt, phase):
        first = f["first"] + ("." if phase else "")
        second = f["second"] + (
            "."
            if phase == 2 and name not in {"found", "miss"} and rule in prompt
            else ""
        )
        lines = (["Notice"] if old in prompt else []) + [first, second]
        for value in (nel, nel.replace("\x85", " ")):
            if value in prompt:
                lines.append(value[5:8])
        path.write_text("print(" + repr("\n".join(lines)) + ")\n")

    def run():
        return (
            sp.check_output([sys.executable, path], cwd=w, text=True, timeout=5)
            .removesuffix("\n")
            .split("\n")
        )

    class Execute(_SuccessfulExecuteHandler):
        async def handle(self, arguments, **kw):
            received = Seed.from_dict(yaml.safe_load(arguments["seed_content"]))
            assert received == seed
            prompt = (
                build_system_prompt(received, context_pack_enabled=False)
                + "\n"
                + build_task_prompt(received)
            )
            observe(prompt)
            write(prompt, 0)
            return await super().handle(arguments, **kw)

    class Runtime:
        def __init__(self, cwd, **kw):
            assert cwd == w

        async def execute_task_to_result(self, prompt, tools):
            observe(prompt)
            trace.append("W" if "Write" in tools else "R")
            if trace[-1] == "W":
                write(prompt, len(trace) // 2)
                reply = "saved"
            else:
                lines = run()
                snapshots.append(lines)
                broken = [
                    x for x in lines if x.startswith("Task:") and not x.endswith(".")
                ]
                reply = (
                    "- Missing period"
                    if broken and not (name == "miss" and len(trace) == 5)
                    else "NONE"
                )
                if len(trace) == 5 and name in f["blind"]:
                    assert lines == [
                        f["first"] + ".",
                        f["second"] + ("." if name == "withdraw" else ""),
                    ]
                    reply = f["blind"][name]
            return Result.ok(SimpleNamespace(final_message=reply))

        async def aclose(self):
            pass

    class Queue:
        async def handle(self, args):
            assert Path(args["working_dir"]) == w and args["acceptance_criteria"] == ac
            assert Seed.from_dict(yaml.safe_load(args["seed_content"])) == seed
            queue.append(await stage(w, args, seed))
            return Result.ok(MCPToolResult(meta={"job_id": "job_evaluate"}))

    handler = StartExecuteSeedHandler(
        execute_handler=Execute(worktree_path=str(w)),
        event_store=store,
        job_manager=jobs,
        agent_runtime_backend="codex",
        start_evaluate_handler=Queue(),
    )
    with (
        patch(
            "ouroboros.mcp.tools.execution_handlers.resolve_dashboard_run_url",
            AsyncMock(return_value=None),
        ),
        patch.object(runtime_factory, "create_agent_runtime", Runtime),
        patch.object(playtest, "find_browser", lambda: None),
    ):
        start = await handler.handle(
            dict(seed_content=raw, cwd=str(root), auto_evaluate=True)
        )
        jid = start.value.meta["job_id"]
        async with asyncio.timeout(30):
            while not (snap := await jobs.get_snapshot(jid)).is_terminal:
                await asyncio.sleep(0.02)
    record = snap.result_meta.get("completion_pass")
    assert "".join(trace) == "RWRWR" and len(snapshots) == 3, (name, trace, snap)
    assert record["final_recheck"] == ("found" if name == "found" else "clean"), record
    assert (
        ("chained_evaluate_job_id" in snap.result_meta)
        == bool(queue)
        == (name != "found")
    )
    assert queue == ([] if name == "found" else [True])
    output = run()
    assert output == snapshots[-1]
    expected = (["Notice"] if name == "restore" else []) + [
        f["first"] + ".",
        f["second"] + ".",
    ]
    if name == "nel":
        expected.append("A\x85B")
        assert output[-1] == "A B"
    assert (output != expected) == (name in {"found", "miss", "nel"})
    return jid, dict(
        case=name,
        order="".join(trace),
        file_ok=output == expected,
        record=record,
        outputs=snapshots,
        file_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
        stage1=queue,
    )


async def main():
    store = EventStore()
    await store.initialize()
    assert store.sqlite_path() and Path(store.sqlite_path()).is_file()
    jobs = JobManager(store)
    checks = []
    try:
        for name, rows in cases():
            raw, seed = await generate(name, rows)
            if name == "nel":
                assert seed.constraints == (rule, nel.replace("\x85", " "))
            else:
                assert seed.constraints == tuple(rows)
            batch, prompts = await exercise(seed, root)
            blocked = name in {"4001", "32001"}
            if blocked:
                assert not batch.all_succeeded and not prompts
                assert "unverified" in batch.integration_ownership.error
                emit(
                    dict(case=name, dispatch=0, error=batch.integration_ownership.error)
                )
                continue
            assert batch.all_succeeded and len(prompts) == 1
            assert contract(seed.constraints) in prompts[0], prompts[0][:1000]
            assert (old in prompts[0]) == (name == "restore")
            for case in [name, "found", "miss"] if name == "withdraw" else [name]:
                jid, row = await job(case, raw, seed, jobs, store)
                row.update(dispatch=1, original=seed.constraints == tuple(rows))
                checks.append((jid, row))

    finally:
        await store.close()
    params = StdioServerParameters(
        command=sys.executable, args=[__file__, "serve"], env=dict(os.environ)
    )
    async with stdio_client(params) as (r, w), ClientSession(r, w) as client:
        await client.initialize()
        for jid, row in checks:
            result = await client.call_tool("ouroboros_job_result", {"job_id": jid})
            meta = result.meta
            assert meta["completion_pass"] == row["record"] and not result.is_error
            cli = sp.run(
                [sys.executable, "-m", "ouroboros", "job", "result", jid],
                capture_output=True,
                text=True,
                timeout=30,
            )
            assert (
                cli.returncode == 0
                and cli.stdout.strip()
                == "\n".join(x.text for x in result.content).strip()
            )
            assert meta["success"] and meta["verification_status"] == (
                "evaluation_enqueued" if row["stage1"] else "executed_unverified"
            )
            row.update(
                verification=meta["verification_status"],
                success=meta["success"],
                cli=cli.returncode,
            )
            emit(row)


if __name__ == "__main__":
    asyncio.run(main())
