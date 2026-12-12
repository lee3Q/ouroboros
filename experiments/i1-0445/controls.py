"""Separate CLI successor controls and a real elapsed completion timeout."""

import asyncio
import json
from pathlib import Path
import sys
from unittest.mock import patch, AsyncMock

from ouroboros.cli.commands import run_successors as cli
from ouroboros.core.types import Result
from ouroboros.mcp.tools.run_evaluate_chain import is_evaluable_run_result
from ouroboros.mcp.types import MCPToolResult
from ouroboros.orchestrator.completion_pass import complete_after_run
from ouroboros.orchestrator.runner import OrchestratorResult


async def main():
    raw = json.loads(Path(sys.argv[1]).read_text())["seed"]
    for case in ("quote", "failed_ac", "cancelled", "summary_only"):
        summary = {"cancelled": True} if case == "cancelled" else {}
        if case == "summary_only":
            summary["completion_pass"] = {"status": "review_failed"}
        run = OrchestratorResult(
            case in ("quote", "summary_only"),
            "session",
            "execution",
            summary=summary,
            final_message='manual quotes "repair_failed"',
        )
        status = await cli._run_status(run, None)
        projected = cli._run_result(run, status=status, worktree_path=None)
        assert "completion_pass" not in projected.meta
        queue = AsyncMock()
        queue.handle.return_value = Result.ok(MCPToolResult(meta={"job_id": "job_control"}))
        with (
            patch.object(cli, "_build_successor_handler", return_value=queue),
            patch.object(cli, "_follow_chain", new_callable=AsyncMock) as follow,
        ):
            await cli.continue_run_into_evaluation(
                run,
                session_repo=None,
                seed_content=raw,
                worktree_path=None,
                working_dir=Path.cwd(),
                runtime_override=None,
                auto_evaluate=True,
                auto_evolve=False,
            )
            assert follow.await_count == queue.handle.await_count == int(case != "cancelled")
        print(
            "Control="
            + json.dumps(
                dict(
                    case=case,
                    status=status,
                    projected_review=False,
                    queued=bool(queue.handle.await_count),
                ),
                sort_keys=True,
            )
        )

    class Stall:
        async def execute_task_to_result(self, prompt, tools):
            await asyncio.Future()

    result = await asyncio.wait_for(
        complete_after_run(
            projected,
            seed_content=raw,
            working_dir=Path.cwd(),
            runtime_backend="codex",
            runtime_factory=lambda **kw: Stall(),
            timeout_seconds=0.05,
            browser_finder=lambda: None,
        ),
        5,
    )
    assert result.meta["completion_pass"]["status"] == "review_failed"
    assert not is_evaluable_run_result(result)
    print('Control={"case":"elapsed_timeout","eligible":false,"review":"review_failed"}')


asyncio.run(main())
