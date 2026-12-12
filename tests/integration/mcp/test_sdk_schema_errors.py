"""Real stdio, SDK and SQLite. Only the malformed output handler is synthetic."""

import asyncio
from contextlib import closing
import os
from pathlib import Path
import sqlite3
import subprocess
import sys

import pytest

pytest.importorskip("mcp.server")
from jsonschema import Draft202012Validator
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

MARK = "SYNTHETIC_SCHEMA_CANARY"


def _offline(event, args):
    if event == "socket.connect" and isinstance(args[1], tuple):
        raise RuntimeError("Network disabled")
    if event == "subprocess.Popen" and Path(args[0]).name != "git":
        raise RuntimeError("Unexpected subprocess")


async def _serve():
    sys.addaudithook(_offline)
    from ouroboros.observability.logging import configure_logging

    configure_logging()
    from ouroboros.core.types import Result
    from ouroboros.mcp.server.adapter import create_ouroboros_server
    from ouroboros.mcp.types import MCPToolDefinition, MCPToolResult
    from ouroboros.persistence.brownfield import BrownfieldStore
    from ouroboros.persistence.event_store import EventStore

    class BadOutput:
        definition = MCPToolDefinition(
            name="bad_output",
            description="Output validation control",
            output_schema={"type": "object", "properties": {"ok": {"type": "boolean"}}},
        )

        async def handle(self, arguments):
            return Result.ok(MCPToolResult((), structured_content={"ok": arguments["value"]}))

    url = "sqlite+aiosqlite:///fixture.db"
    events, brown = EventStore(url), BrownfieldStore(url)
    await events.initialize()
    await brown.initialize()
    try:
        server = create_ouroboros_server(
            event_store=events, brownfield_store=brown, project_dir=Path.cwd(), durable_jobs=False
        )
        server.register_tool(BadOutput())
        await server.serve()
    finally:
        await brown.close()
        await events.close()


def _sample(prop):
    if "enum" in prop:
        return prop["enum"][0]
    return {"string": "ok", "integer": 1, "number": 1, "boolean": True, "array": [], "object": {}}[
        prop["type"]
    ]


def _invalid_inputs(schema):
    props = schema["properties"]
    valid = {key: _sample(props[key]) for key in schema["required"]}
    validator = Draft202012Validator(schema)
    validator.validate(valid)
    for key, prop in props.items():
        yield {**valid, key: [MARK] if prop.get("type") == "object" else {MARK: MARK}}
        if "items" in prop:
            yield {**valid, key: [[MARK]]}
        if "maxItems" in prop:
            yield {**valid, key: [_sample(prop["items"])] * (prop["maxItems"] + 1), "extra": MARK}
    for key in valid:
        yield {**{k: v for k, v in valid.items() if k != key}, "extra": MARK}


def _dump(project):
    with closing(sqlite3.connect(project / "fixture.db")) as db:
        return list(db.iterdump())


async def test_sdk_schema_errors(tmp_path):
    project = tmp_path / "project"
    project.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=project, check=True)
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).resolve())],
        cwd=project,
        env={
            "HOME": str(tmp_path),
            "DO_NOT_TRACK": "1",
            "PYTHONPATH": str(Path(__file__).resolve().parents[3] / "src"),
        },
    )
    async with Client(params, read_timeout_seconds=30) as client:
        schemas = {tool.name: tool.input_schema for tool in (await client.list_tools()).tools}
        del schemas["bad_output"]
        assert len(schemas) >= 37
        before = _dump(project)
        for name, schema in schemas.items():
            validator = Draft202012Validator(schema)
            for args in _invalid_inputs(schema):
                assert not validator.is_valid(args), (name, args)
                reply = await client.call_tool(name, args)
                assert reply.is_error and MARK not in reply.model_dump_json(), name

        item = {"question": "ok", "answer": MARK}
        for args, diagnostic in [
            ({"answers": [], "extra": MARK}, "(minItems) at $.answers"),
            ({"answer": MARK, "answers": [item]}, "(not) at $"),
            ({"answers": [{"question": MARK}]}, "(required) at $.answers[0].answer"),
            ({"answers": [{**item, MARK: MARK}]}, "(additionalProperties) at $.answers[0]"),
            ({"answers": [{**item, "question": ""}]}, "(minLength) at $.answers[0].question"),
            ({"answers": [{**item, "question": {MARK: 1}}]}, "(type) at $.answers[0].question"),
        ]:
            reply = await client.call_tool("ouroboros_pm_interview", args)
            assert reply.is_error and diagnostic in reply.content[0].text
            assert MARK not in reply.model_dump_json()
        assert _dump(project) == before
        reply = await client.call_tool("bad_output", {"value": MARK})
        assert (
            reply.is_error
            and "Output schema validation failed (type) at $.ok" in reply.content[0].text
        )
        assert MARK not in reply.model_dump_json()
        reply = await client.call_tool("ouroboros_project_status", {})
        assert not reply.is_error and reply.structured_content["run_count"] == 0
        target = project / "sample"
        target.mkdir()
        reply = await client.call_tool(
            "ouroboros_brownfield", {"action": "register", "path": str(target), "name": "sample"}
        )
        assert not reply.is_error and _dump(project) != before

    stderr = (tmp_path / "stderr").read_text()
    assert stderr.count("mcp.server.call_tool.start") == 3
    logs = "".join(path.read_text() for path in tmp_path.rglob("*.log"))
    assert "Output schema validation failed" in logs
    assert "Traceback (most recent call last)" not in stderr
    assert MARK not in logs + stderr


if __name__ == "__main__":
    with Path("../stderr").open("x") as stream:
        os.dup2(stream.fileno(), 2)
        asyncio.run(_serve())
