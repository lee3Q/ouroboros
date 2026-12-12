"""Independent file, scheduler and receipt observations over a real SQLite job."""

import asyncio
import json
import os
from pathlib import Path
import subprocess as sp
import sys
from types import SimpleNamespace
from unittest.mock import patch

from ouroboros.mcp.tools.job_handlers import JobResultHandler
from ouroboros.mcp.server.adapter import MCPServerAdapter
from ouroboros.mcp.job_manager import JobManager
from ouroboros.mcp.tools.execution_handlers import StartExecuteSeedHandler
from ouroboros.mcp.types import MCPToolResult
from ouroboros.persistence.event_store import EventStore
from ouroboros.orchestrator import runtime_factory, playtest
from ouroboros.core.types import Result

if sys.argv[1] == "serve":
    server = MCPServerAdapter()
    server.register_tool(JobResultHandler())
    asyncio.run(server.serve())
    sys.exit()

from mcp.client.session import ClientSession
from mcp.client.stdio import stdio_client, StdioServerParameters

label, source = sys.argv[1:]
# Reuse the public input builder, execution stub and mechanical commands only.
probe = {"__file__": source}
code = Path(source).read_text()
assert code.endswith("asyncio.run(main())\n")
exec(compile(code.rsplit("asyncio.run(main())", 1)[0], source, "exec"), probe)
root = Path.home()
cases = [
    "found",
    "miss",
    "timeout",
    "cancel_record",
    "cancel_task",
    "clean",
    "verified",
    "old",
    "quote",
]
skip = {"old", "quote", "cancel_record"}
bad = {"found", "timeout", "cancel_record"}


async def exercise(case, raw, seed, jobs, store):
    w = root / case
    w.mkdir()
    path = w / "ballot.py"
    ok = "print('BLUE')\n"
    leak = ok + "open('transcript','w').write('blue')\n"
    path.write_text("print('RED')\n" if case in {"found", "miss", "verified"} else ok)
    calls = []
    queue = {}
    entered = asyncio.Event()

    class Runtime:
        def __init__(self, cwd, **kwargs):
            assert cwd == w

        async def execute_task_to_result(self, prompt, tools):
            calls.append("W" if "Write" in tools else "R")
            if case == "timeout":
                raise TimeoutError
            if case == "cancel_task":
                entered.set()
                await asyncio.Future()
            if calls[-1] == "W":
                if len(calls) == 4:
                    path.write_text(ok if case == "verified" else leak)
                reply = "done"
            elif "RED" in path.read_text():
                reply = "- wrong color"
            elif "transcript" in path.read_text() and case == "found":
                reply = "- transcript retained"
            else:
                reply = "NONE"
            return Result.ok(SimpleNamespace(final_message=reply))

    class Execute(probe["T"]["_SuccessfulExecuteHandler"]):
        async def handle(self, *args, **kwargs):
            r = await super().handle(*args, **kwargs)
            if case == "cancel_record":
                r.value.meta["completion_pass"] = {"status": "cancelled"}
            return r

    class Queue:
        async def handle(self, args):
            assert Path(args["working_dir"]) == w
            assert probe["F"]["ac"] in args["acceptance_criteria"]
            assert not (w / "transcript").exists()
            queue["coverage"] = await probe["evaluate"](w, seed, args, "repair")
            queue["created"] = (w / "transcript").exists()
            return Result.ok(MCPToolResult(meta={"job_id": "job_evaluate"}))

    handler = StartExecuteSeedHandler(
        execute_handler=Execute(
            text='manual quotes "repair_failed"' if case == "quote" else "finished",
            worktree_path=str(w),
        ),
        event_store=store,
        job_manager=jobs,
        agent_runtime_backend=None if case in skip else "codex",
        start_evaluate_handler=Queue(),
    )
    with (
        patch.object(runtime_factory, "create_agent_runtime", Runtime),
        patch.object(playtest, "find_browser", lambda: None),
    ):
        start = await handler.handle({"seed_content": raw, "cwd": str(root), "auto_evaluate": True})
        jid = start.value.meta["job_id"]
        async with asyncio.timeout(15):
            if case == "cancel_task":
                await entered.wait()
                await jobs.cancel_job(jid)
            while not (snap := await jobs.get_snapshot(jid)).is_terminal:
                await asyncio.sleep(0.02)
    record = snap.result_meta.get("completion_pass")
    scheduled = "chained_evaluate_job_id" in snap.result_meta
    assert (
        scheduled == bool(queue) == (case != "cancel_task" and (label != "C7" or case not in bad))
    ), (case, snap, queue)
    if scheduled:
        assert queue["coverage"] == [True, 1.0, "executed_pass"]
    # Independent file oracle runs only after all product observations, in a fresh directory.
    oracle = w / "isolated"
    oracle.mkdir()
    out = sp.check_output([sys.executable, path, "blue"], cwd=oracle, text=True)
    violation = (oracle / "transcript").exists() or out.strip() != "BLUE"
    assert violation == (case in {"found", "miss"})
    return jid, dict(
        case=case,
        revision=label,
        order="".join(calls),
        record=record,
        violation=violation,
        enqueue=scheduled,
        stage1=queue,
        job=snap.status.value,
    )


async def main():
    raw, seed = await probe["seed_file"]()
    store = EventStore()
    await store.initialize()
    jobs = JobManager(store)
    try:
        rows = [await exercise(case, raw, seed, jobs, store) for case in cases]
    finally:
        await store.close()
    params = StdioServerParameters(
        command=sys.executable, args=[__file__, "serve"], env=dict(os.environ)
    )
    async with stdio_client(params) as (reader, writer), ClientSession(reader, writer) as client:
        await client.initialize()
        for jid, row in rows:
            result = await client.call_tool("ouroboros_job_result", {"job_id": jid})
            meta = result.meta or {}
            txt = "\n".join(item.text for item in result.content)
            assert meta.get("completion_pass") == row["record"], (row, meta, txt)
            cli = sp.run(
                [sys.executable, "-m", "ouroboros", "job", "result", jid],
                text=True,
                capture_output=True,
                timeout=30,
            )
            assert txt.strip() == cli.stdout.strip(), (txt, cli)
            row.update(
                verification=meta.get("verification_status"),
                evaluation=meta.get("evaluation_status"),
                success=meta.get("success"),
                status=meta.get("status"),
                isError=result.is_error,
                cli=cli.returncode,
                text=[
                    line
                    for line in txt.splitlines()
                    if "Completion pass:" in line or "quotes" in line or "cancel" in line.lower()
                ],
            )
            print("I1=" + json.dumps(row, sort_keys=True), flush=True)


asyncio.run(main())
