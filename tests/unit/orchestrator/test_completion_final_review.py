"""A withdrawn feature must not return unnoticed in the last worker write."""

import subprocess
import sys

import pytest
import yaml

from ouroboros.core.types import Result
from ouroboros.evaluation import EvaluationContext, EvaluationPipeline, PipelineConfig
from ouroboros.evaluation.mechanical import MechanicalConfig
from ouroboros.mcp.job_manager import JobManager
from ouroboros.mcp.tools.execution_handlers import StartExecuteSeedHandler
from ouroboros.mcp.types import MCPToolResult
from ouroboros.orchestrator import playtest, runtime_factory
from ouroboros.persistence.event_store import EventStore
from tests.unit.mcp.tools.test_run_evaluate_chaining import (
    _SuccessfulExecuteHandler,
    _wait_terminal,
)
from tests.unit.orchestrator.test_completion_pass import _Factory, _seed_content

AC = "A spoken blue selection prints BLUE without recording"
HISTORY = (
    "Show red and blue. Save a transcript.",
    "Correction: discard the transcript. Keep both choices.",
)


async def _evaluate(directory, criterion, guard):
    python = sys.executable
    config = MechanicalConfig(
        working_dir=directory,
        coverage_command=(
            "sh",
            "-ec",
            '"$1" -m coverage run ballot.py blue && "$1" -m coverage report',
            "test",
            python,
        ),
        test_command=("sh", "-ec", '"$1" ballot.py blue && test ! -e transcript', "test", python)
        if guard
        else None,
    )
    pipeline = EvaluationPipeline(
        llm_adapter=object(),
        config=PipelineConfig(stage2_enabled=False, stage3_enabled=False, mechanical=config),
    )
    result = await pipeline.evaluate(
        EvaluationContext(
            execution_id="ballot",
            seed_id="ballot",
            current_ac=criterion,
            artifact=(directory / "ballot.py").read_text(),
        )
    )
    assert result.is_ok
    stage = result.value.stage1_result
    return result.value.final_approved, stage.coverage_score, stage.disposition.value


@pytest.mark.asyncio
@pytest.mark.parametrize("withdrawn", [True, False])
async def test_ballot_after_last_write(tmp_path, monkeypatch, withdrawn):
    data = yaml.safe_load(_seed_content(expected=("Keep a searchable transcript",)))
    data["goal"] = "Build an offline voice ballot for two speakers choosing red or blue."
    data["acceptance_criteria"] = [AC]
    data["sourced_scope"].update(
        goal=data["goal"], constraints=["Never store audio"], acceptance_criteria=[AC]
    )
    data["requester_answers"] = [
        {"question": "What to keep?", "answer": answer} for answer in HISTORY
    ]
    ballot = tmp_path / "ballot.py"
    ballot.write_text("print('RED')\n")
    factory = _Factory(["- ignores blue", "done", "- still red", "done", "NONE"])
    reviews = []
    queued = []

    async def fix():
        ballot.write_text("print('RED')\n")

    async def repair():
        code = "import sys\nprint(sys.argv[1].upper())\n"
        if withdrawn:
            code += "open('transcript','w').write(sys.argv[1])\n"
        ballot.write_text(code)

    async def inspect_ballot():
        # Read code only. Running it here would create the very side effect
        # the queue and the independent executable control need to measure.
        code = ballot.read_text()
        reviews.append(code)
        if "transcript" in code:
            factory.runtimes[-1].reply = "- ballot.py saved a transcript"
        elif "RED" in code:
            factory.runtimes[-1].reply = "- ballot.py ignores blue"
        else:
            factory.runtimes[-1].reply = "NONE"

    factory.actions = {0: inspect_ballot, 1: fix, 2: inspect_ballot, 3: repair, 4: inspect_ballot}
    monkeypatch.setattr(runtime_factory, "create_agent_runtime", factory)
    monkeypatch.setattr(playtest, "find_browser", lambda: None)

    class Queue:
        async def handle(self, args):
            assert not (tmp_path / "transcript").exists()
            queued.append(await _evaluate(tmp_path, args["acceptance_criteria"][0], False))
            assert args["working_dir"] == str(tmp_path)
            return Result.ok(MCPToolResult(content=(), meta={"job_id": "job_evaluate"}))

    store = EventStore("sqlite+aiosqlite:///:memory:")
    await store.initialize()
    try:
        jobs = JobManager(store)
        handler = StartExecuteSeedHandler(
            execute_handler=_SuccessfulExecuteHandler(worktree_path=str(tmp_path)),
            event_store=store,
            job_manager=jobs,
            agent_runtime_backend="codex",
            start_evaluate_handler=Queue(),
        )
        start = await handler.handle(
            {"seed_content": yaml.safe_dump(data), "cwd": str(tmp_path), "auto_evaluate": True}
        )
        run = await _wait_terminal(jobs, start.value.meta["job_id"])
    finally:
        await store.close()

    assert reviews == ["print('RED')\n", "print('RED')\n", ballot.read_text()]
    assert ["Write" in c["tools"] for c in factory.calls] == [False, True, False, True, False]
    for call in factory.calls:
        assert all(term in call["prompt"] for term in ("Never store audio", AC, *HISTORY))
    record = run.result_meta["completion_pass"]
    assert record["final_recheck"] == ("found" if withdrawn else "clean")
    assert record["final_regressions"] == (["ballot.py saved a transcript"] if withdrawn else [])
    assert record["status"] == ("fix_failed" if withdrawn else "fixed")
    assert record["repair"] == ("repair_failed" if withdrawn else "repaired")
    assert (
        subprocess.check_output([sys.executable, ballot, "blue"], cwd=tmp_path, text=True).strip()
        == "BLUE"
    )
    passed = (True, 1.0, "executed_pass")
    if withdrawn:
        # Counterfactual only. Coverage alone would accept the same violating bytes.
        assert await _evaluate(tmp_path, AC, False) == passed
        assert (tmp_path / "transcript").read_text() == "blue"
        assert await _evaluate(tmp_path, AC, True) == (False, 1.0, "executed_fail")
        assert not queued
        assert "chained_evaluate_job_id" not in run.result_meta
    else:
        assert queued == [passed]
        assert run.result_meta["chained_evaluate_job_id"] == "job_evaluate"
        assert not (tmp_path / "transcript").exists()
