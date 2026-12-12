"""Offline X1 boundary probes. Run via matrix.py."""

import asyncio
import json
from pathlib import Path
import runpy
import subprocess
import sys
from types import SimpleNamespace
from unittest.mock import patch

from ouroboros.auto.adapters import LLMAnswerRefiner, load_seed, save_seed
from ouroboros.auto.answerer import UNREQUESTED_CHANGE_FAILURE, AutoAnswerer
from ouroboros.auto.expectations import ExpectedExperience
from ouroboros.auto.interview_driver import AutoInterviewDriver
from ouroboros.auto.investigator import mark_refined
from ouroboros.auto.ledger import LedgerEntry, SeedDraftLedger
from ouroboros.auto.ledger_seed import synthesize_seed_from_ledger, with_ledger_carryover
from ouroboros.auto.requester import requester_answer
from ouroboros.auto.state import AutoPipelineState
from ouroboros.cli.commands.run import _load_seed_from_yaml
from ouroboros.core.types import Result
from ouroboros.evaluation import EvaluationContext, EvaluationPipeline, PipelineConfig
from ouroboros.evaluation.mechanical import MechanicalConfig
from ouroboros.orchestrator import completion_pass, playtest, runtime_factory
from ouroboros.persistence.event_store import EventStore

F = json.loads(Path(__file__).with_name("fixture.json").read_text())
T = runpy.run_path("tests/unit/mcp/tools/test_run_evaluate_chaining.py")
root = Path.home()
errors = []


def check(ok, label):
    if not ok:
        errors.append(label)


async def seed_file():
    goal = F["goal"]
    ledger = SeedDraftLedger.from_goal(goal)
    a = AutoAnswerer()
    prompts = []

    class Model:
        async def complete(self, messages, config):
            prompts.append(messages[1].content)
            return Result.ok(SimpleNamespace(content="Reject an unrecognized spoken color."))

    driver = AutoInterviewDriver(backend=None, answer_refiner=LLMAnswerRefiner(Model()))
    state = AutoPipelineState(goal=goal, cwd=str(root))
    q = F["question"]
    draft = a.answer(q, ledger)
    assert "actors" in dict(draft.ledger_updates)
    for question, d in [
        (q, draft),
        ("What happens on silence?", a.answer_gap("failure_modes", ledger)),
    ]:
        refined = await driver._refine_answer(d, question, state, ledger)
        a.apply(mark_refined(d, refined), ledger, question=question, asked=question)
    assert len(prompts) >= 5
    check(not any("single local user" in p.lower() or "command/API" in p for p in prompts), "actor")
    check(not any(UNREQUESTED_CHANGE_FAILURE in p for p in prompts), "stock")
    for i, text in enumerate(F["history"], 1):
        a.apply(requester_answer(draft, text, i, question=q), ledger, question=q, asked=q)
    for section, key in [("constraints", "constraint"), ("acceptance_criteria", "ac")]:
        ledger.add_entry(section, LedgerEntry(key, F[key], "user_goal", 1.0, "confirmed"))
    for gap in ledger.open_gaps():
        if gap in ledger.open_gaps():
            a.apply(a.answer_gap(gap, ledger), ledger, question=gap)
    seed = with_ledger_carryover(
        synthesize_seed_from_ledger(ledger),
        ledger,
        expected=ExpectedExperience(tuple(F["expected"])),
    )
    path = Path(save_seed(seed, seeds_dir=root / "seeds"))
    loaded = load_seed(path)
    assert _load_seed_from_yaml(path)["goal"] == goal and loaded.to_dict() == seed.to_dict()
    check(
        [x.answer for x in loaded.requester_answers] == F["history"]
        and F["constraint"] in loaded.sourced_scope.constraints
        and F["ac"] in loaded.sourced_scope.acceptance_criteria,
        "seed",
    )
    cli = subprocess.run(
        [
            sys.executable,
            "-m",
            "ouroboros",
            "run",
            "workflow",
            str(path),
            "--no-orchestrator",
            "--dry-run",
        ],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert cli.returncode == 0 and "Dry run" in cli.stdout, (cli.stdout, cli.stderr)
    return path.read_text(), loaded


async def evaluate(w, seed, args, case):
    py = sys.executable
    # The real executable receives the transcribed selection. The two reports
    # have separate data files, so neither can overwrite the other's result.
    script = """set -eu
"$1" -m coverage run --data-file=.high ballot.py blue
"$1" -m coverage report --data-file=.high
"""
    if case == "mixed":
        script += """"$1" -m coverage run --data-file=.low low.py
"$1" -m coverage report --data-file=.low --format=markdown
"""
    if case in ("sales", "decimal_sales"):
        table = F["sales"]
        if case == "decimal_sales":
            table = table.replace("4 | 3", "4.00 | 3.00")
        (w / "sales.md").write_text(table)
        script += "cat sales.md\n"
    if case == "low":
        script = 'set -eu\n"$1" -m coverage run low.py\n"$1" -m coverage report\n'
    config = MechanicalConfig(
        working_dir=w,
        coverage_command=None if case == "none" else ("sh", "-c", script, "x1", py),
        test_command=(py, "-m", "pytest", "-q")
        if case == "no_tests"
        else ("sh", "-c", 'set -eu; "$1" ballot.py blue; test ! -e transcript', "x1", py)
        if case == "guard"
        else None,
    )
    pipeline = EvaluationPipeline(
        llm_adapter=object(),
        config=PipelineConfig(stage2_enabled=False, stage3_enabled=False, mechanical=config),
    )
    result = await pipeline.evaluate(
        EvaluationContext(
            execution_id="x1-" + case,
            seed_id=seed.metadata.seed_id,
            current_ac=args["acceptance_criteria"][0],
            artifact=(w / "ballot.py").read_text(),
        )
    )
    assert result.is_ok, result
    r = result.value
    return [r.final_approved, r.stage1_result.coverage_score, r.stage1_result.disposition.value]


async def chain(raw, seed, broken):
    w = root / ("broken" if broken else "clean")
    w.mkdir()
    product = w / "ballot.py"
    product.write_text("print('RED')\n")
    (w / "low.py").write_text("def run():\n    x=1\n    y=2\n    return x+y\n")
    calls = []
    observed = {}

    def ballot():
        return subprocess.check_output([sys.executable, product, "blue"], cwd=w, text=True).strip()

    assert ballot() == "RED"

    class Runtime:
        def __init__(self, *, cwd, **kwargs):
            assert cwd == w

        async def execute_task_to_result(self, prompt, tools):
            calls.append("W" if "Write" in tools else "R")
            index = len(calls)
            check(
                all(term in prompt for term in [F["constraint"], F["ac"], *F["history"]]),
                "scope" + str(index),
            )
            if index == 1:
                assert F["expected"][1] in prompt
                reply = "- ballot.py ignores blue"
            elif index in (2, 4):
                assert calls[-1] == "W"
                code = "import sys\nprint(sys.argv[1].upper())\n"
                if broken:
                    code = (
                        "print('RED')\n"
                        if index == 2
                        else code + "open('transcript','w').write(sys.argv[1])\n"
                    )
                product.write_text(code)
                reply = "fixed"
            elif ballot() != "BLUE":
                reply = "- ballot.py still ignores blue"
            elif (w / "transcript").exists():
                reply = "- ballot.py saved a transcript"
            else:
                reply = "NONE"
            return Result.ok(SimpleNamespace(final_message=reply))

    class Queue:
        async def handle(self, args):
            assert Path(args["working_dir"]) == w and F["ac"] in args["acceptance_criteria"]
            observed["order"] = "".join(calls)
            check(calls[-1] == "R", "missing_recheck")
            if broken:
                assert not (w / "transcript").exists()
            for case, expected in F["approve"].items():
                if (case in ("repair", "guard")) != broken:
                    continue
                observed[case] = await evaluate(w, seed, args, case)
                approved = observed[case][0]
                if case == "repair":
                    observed["at_approval"] = (w / "transcript").exists()
                check(
                    approved == expected, ("wrong_approval:" if approved else "false_block:") + case
                )
            observed["transcript"] = (w / "transcript").exists()
            if broken:
                check(not observed["transcript"], "correction_violated")
            else:
                assert ballot() == "BLUE" and not observed["transcript"]
            return Result.ok(T["MCPToolResult"](content=(), meta={"job_id": "job_evaluate"}))

    store = EventStore("sqlite+aiosqlite:///:memory:")
    await store.initialize()
    try:
        with (
            patch.object(runtime_factory, "create_agent_runtime", Runtime),
            patch.object(playtest, "find_browser", lambda: None),
        ):
            jobs = T["JobManager"](store)
            handler = T["StartExecuteSeedHandler"](
                execute_handler=T["_SuccessfulExecuteHandler"](worktree_path=str(w)),
                event_store=store,
                job_manager=jobs,
                agent_runtime_backend="codex",
                start_evaluate_handler=Queue(),
            )
            start = await handler.handle(
                {"seed_content": raw, "cwd": str(root), "auto_evaluate": True}
            )
            run = await T["_wait_terminal"](jobs, start.value.meta["job_id"])
            assert run.result_meta.get("chained_evaluate_job_id") == "job_evaluate", (
                run.result_meta,
                observed,
            )
            record = run.result_meta["completion_pass"]
            observed["recheck"] = record.get("recheck")
            observed["repair_status"] = record.get("repair")
            assert observed["order"].startswith("RWR")
            return observed
    finally:
        await store.close()


async def main():
    raw, seed = await seed_file()
    vote = completion_pass.parse_pick("Version 1 and version 2 tied")
    check(vote == 0, "ambiguous_vote")
    assert completion_pass.parse_pick("Version 2.") == 2
    normal = await chain(raw, seed, False)
    broken = await chain(raw, seed, True)
    print(
        "X1="
        + json.dumps(dict(vote=vote, normal=normal, broken=broken, failures=sorted(set(errors))))
    )


asyncio.run(main())
