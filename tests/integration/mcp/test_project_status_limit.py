"""Exercise the advertised integer contract over real MCP stdio and SQLite."""

from pathlib import Path
import sys

import pytest

pytest.importorskip("mcp.server")
from jsonschema import Draft202012Validator
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters

from ouroboros.persistence.event_store import EventStore, sqlite_database_url
from tests.integration.mcp import test_sdk_schema_errors as stdio
from tests.unit.mcp.tools.test_project_status_handler import _project, _start


async def test_project_status_limit(tmp_path: Path) -> None:
    root = tmp_path / "project"
    project = _project(root)
    store = EventStore(sqlite_database_url(root / "fixture.db"))
    await store.initialize()
    try:
        for name in ("app", "lib"):
            await store.append(_start(project, session_id=name, workspace_path=name))
    finally:
        await store.close()

    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(stdio.__file__).resolve())],
        cwd=root,
        env={
            "HOME": str(tmp_path),
            "DO_NOT_TRACK": "1",
            "PYTHONPATH": str(Path(__file__).resolve().parents[3] / "src"),
        },
    )
    name = "ouroboros_project_status"
    async with Client(params, read_timeout_seconds=30) as client:
        tool = next(t for t in (await client.list_tools()).tools if t.name == name)
        validator = Draft202012Validator(tool.input_schema)
        before = stdio._dump(root)

        async def call(args, *, schema_valid=True):
            assert validator.is_valid(args) is schema_valid
            reply = await client.call_tool(name, args)
            assert stdio._dump(root) == before
            return reply

        for value in (1.5, True, False, "1", None):
            reply = await call({"limit": value}, schema_valid=False)
            assert reply.is_error and reply.structured_content is None
            assert "Input schema validation failed (type) at $.limit" in reply.content[0].text
        for value in (0, -1, 0.0, -1.0):
            reply = await call({"limit": value})
            assert reply.is_error and reply.structured_content is None
            assert reply.content[0].text == "limit must be a positive integer"

        one = await call({"workspace": "app", "limit": 1})
        assert not one.is_error and one.structured_content["run_count"] == 1
        full = await call({})
        assert not full.is_error and full.structured_content["run_count"] == 2
        limited = await call({"limit": 1})
        assert limited.is_error and limited.structured_content is None
        assert "exceeding the explicit limit 1" in limited.content[0].text

        assert await call({"workspace": "app", "limit": 1.0}) == one
        assert await call({"limit": 1.0}) == limited
        for value in (2, 2.0, 100, 100.0, 101):
            assert await call({"limit": value}) == full
