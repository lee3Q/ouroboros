"""Replay P2's exact writes and responses under C7, varying final observation only."""

import asyncio
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace

from ouroboros.core.types import Result
from ouroboros.mcp.tools.run_evaluate_chain import is_evaluable_run_result
from ouroboros.mcp.types import ContentType, MCPContentItem, MCPToolResult
from ouroboros.orchestrator.completion_pass import complete_after_run


async def check(p, data, aware):
    calls = data["calls"]
    with tempfile.TemporaryDirectory() as tmp:
        file = Path(tmp) / "badge.json"
        file.write_text(json.dumps(calls[0]["after"]))
        seen = []

        class Runtime:
            async def execute_task_to_result(self, prompt, tools):
                seen.append("W" if "Write" in tools else "R")
                before = json.loads(file.read_text())
                if len(seen) < len(calls):
                    call = calls[len(seen)]
                    assert before == call["before"]
                    assert ("Write" in tools) == (call["stage"] in ("fix", "repair"))
                    if "Write" in tools:
                        file.write_text(json.dumps(call["after"]))
                    reply = call["reply"]
                else:
                    assert seen == list("RWRWR")
                    assert before["title"] == before["frame"] == "ready"
                    reply = (
                        "- badge fields differ" if aware and before != data["expected"] else "NONE"
                    )
                return Result.ok(SimpleNamespace(final_message=reply))

        run = MCPToolResult(
            content=(MCPContentItem(type=ContentType.TEXT, text="done"),),
            meta={"status": "completed", "success": True},
        )
        result = await complete_after_run(
            run,
            seed_content=data["seed"],
            working_dir=Path(tmp),
            runtime_backend="codex",
            runtime_factory=lambda **kw: Runtime(),
            browser_finder=lambda: None,
        )
        record = result.meta["completion_pass"]
        violation = json.loads(file.read_text()) != data["expected"]
        assert violation == (not data["file_ok"])
        assert len(seen) == (1 if len(calls) == 2 else 5)
        assert is_evaluable_run_result(result) == (not (violation and aware))
        return dict(
            path=str(p.relative_to(root)),
            violation=violation,
            aware=aware,
            order="".join(seen),
            final=record.get("final_recheck"),
            status=record["status"],
            success=result.meta["success"],
            eligible=is_evaluable_run_result(result),
        )


root = Path(sys.argv[1])


async def main():
    paths = sorted(root.glob("*/*-*.json"))
    assert len(paths) == 48
    for p in paths:
        data = json.loads(p.read_text())
        for aware in (False, True):
            print("P2=" + json.dumps(await check(p, data, aware), sort_keys=True), flush=True)


asyncio.run(main())
