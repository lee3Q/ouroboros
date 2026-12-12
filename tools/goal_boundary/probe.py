"""Replay public goal fixtures through the handler and the installed MCP SDK."""

import asyncio
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory

from jsonschema import Draft202012Validator
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters
from mcp.shared.exceptions import MCPError
import yaml

from ouroboros.bigbang.interview import InterviewState, InterviewStatus
from ouroboros.bigbang.session_seed import GOAL_GAP_QUESTION
from ouroboros.mcp.tools.approval_manifest import digest
from ouroboros.mcp.tools.authoring_handlers import GenerateSeedHandler

TOOL = "ouroboros_generate_seed"
GOAL = "  승인한 목표 🌱\n두 번째 줄  "
OBJECT = {"x": 1}


async def serve():
    from ouroboros.observability.logging import configure_logging

    configure_logging()
    from ouroboros.mcp.server.adapter import create_ouroboros_server
    from ouroboros.persistence.event_store import EventStore

    store = EventStore("sqlite+aiosqlite:///fixture.db")
    await store.initialize()
    try:
        server = create_ouroboros_server(
            event_store=store,
            state_dir=Path.cwd(),
            project_dir=Path.cwd(),
            runtime_backend="codex",
            durable_jobs=False,
        )
        await server.serve()
    finally:
        await store.close()


def fixtures(root):
    state = InterviewState(
        interview_id="demo",
        status=InterviewStatus.COMPLETED,
        ambiguity_score=0.04,
        initial_context="Old goal.",
    )
    (root / "interview_demo.json").write_text(state.model_dump_json())
    for goal in [OBJECT, ["x"], 7, True, False, 0, None, "", "  ", "한글 🌱\n둘", '{"x": 1}']:
        yield (
            repr(goal),
            {"session_context": {"goal": goal, "acceptance_criteria": ["It opens."]}},
            goal if isinstance(goal, str) and goal.strip() else None,
        )
    for goal in [GOAL, OBJECT]:
        entries = [
            {
                "source_id": "initial",
                "slot": "initial",
                "kind": "history",
                "text": state.initial_context,
                "decision": "archive",
            },
            {
                "source_id": "host.g",
                "slot": "g",
                "kind": "goal",
                "text": goal,
                "decision": "approve",
            },
            {
                "source_id": "host.ac",
                "slot": "ac",
                "kind": "criterion",
                "text": "It opens.",
                "decision": "approve",
            },
        ]
        args = {
            "session_id": "demo",
            "client_gates": ["seed_ready_acceptance_guard", "restate_goal_approved"],
            "approval_manifest": {
                "version": "v1",
                "snapshot": digest(state),
                "human_decision": "approve_complete",
                "approved_constraint_count": 0,
                "entries": entries,
            },
        }
        yield "manifest " + repr(goal), args, goal if isinstance(goal, str) else "error"
        if isinstance(goal, str):
            yield "mixed", dict(args, session_context={"goal": OBJECT}), "error"


def outcome(body):
    if "--- Seed YAML ---\n" in body:
        return yaml.safe_load(body.split("--- Seed YAML ---\n", 1)[1])["goal"]
    assert GOAL_GAP_QUESTION in body, body
    return None


async def run(root):
    cases = list(fixtures(root))
    handler = GenerateSeedHandler(data_dir=root, agent_runtime_backend="codex")
    # Keep provider executables off the server PATH, including version probes.
    bin_dir = root / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "codex"
    stub.write_text("#!/bin/sh\nexit 126\n")
    stub.chmod(0o700)
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).resolve()), "serve"],
        cwd=root,
        env={"PATH": str(bin_dir), "HOME": str(root), "PYTHONPATH": str(Path.cwd() / "src")},
    )
    failed = []
    async with Client(params, read_timeout_seconds=30) as client:
        schema = next(t.input_schema for t in (await client.list_tools()).tools if t.name == TOOL)
        print(schema["properties"]["session_context"])
        validator = Draft202012Validator(schema)
        for label, args, expected in cases:
            validator.validate(args)
            result = await handler.handle(args)
            direct = "error" if result.is_err else outcome(result.value.content[0].text)
            try:
                reply = await client.call_tool(TOOL, args)
            except MCPError as exc:
                assert exc.data["error_code"] == "approval_required"
                assert result.is_err and result.error.error_code == "approval_required"
                wire = "error"
            else:
                assert not reply.is_error
                wire = outcome(reply.content[0].text)
            print(label, "schema OK, direct", repr(direct), "stdio", repr(wire), flush=True)
            if not direct == wire == expected:
                failed.append(label)
    assert not failed, failed


def offline(event, args):
    if event == "socket.__new__" and args[1] in (socket.AF_INET, socket.AF_INET6):
        raise PermissionError("offline fixture")


if __name__ == "__main__":
    sys.addaudithook(offline)
    if sys.argv[1:] == ["serve"]:
        asyncio.run(serve())
    else:
        with TemporaryDirectory() as directory:
            asyncio.run(run(Path(directory)))
