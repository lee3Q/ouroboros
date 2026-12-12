"""Real MCP handler and disk CAS, with deterministic transport and writer barriers."""

import asyncio
import json
import threading
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from ouroboros.bigbang import interview
from ouroboros.bigbang.interview import InterviewEngine, InterviewRound
from ouroboros.core.types import Result
from ouroboros.mcp.tools.choice_revision_handler import ChoiceRevisionHandler

KEY = "first_question_revision"
PRES = "first_question_presentation"
SINGLE = {"selected_first_choice": 2}
EMAIL = "[from-user] Email"
pytestmark = pytest.mark.asyncio


def setup_handler(root, multi=False):
    display = {
        "question": "Which columns to export?",
        "choices": ["Name", "Email", "City"],
        "multi_select": multi,
        "direct_input_label": "Other",
    }
    transport = SimpleNamespace(
        complete=AsyncMock(
            side_effect=[
                Result.ok(SimpleNamespace(content=json.dumps(display))),
                Result.ok(SimpleNamespace(content="Which channel?")),
            ]
        )
    )
    engine = InterviewEngine(llm_adapter=transport, state_dir=root, model="synthetic")
    handler = ChoiceRevisionHandler(interview_engine=engine, llm_adapter=transport, data_dir=root)
    start = {
        "initial_context": "Export a roster",
        "structured_first_question": True,
        "multi_select_first_question": multi,
        "cwd": str(root),
    }
    return handler, engine, start


async def open_question(root, multi=False):
    handler, engine, start = setup_handler(root, multi)
    shown = (await handler.handle(start)).value.meta
    sid = shown["session_id"]
    assert shown[PRES]["choices"][1] == "Email"
    request = {"session_id": sid, KEY: shown[KEY]}
    return handler, engine, request, engine.state_dir / f"interview_{sid}.json"


def swap(state):
    row = state.rounds[0].model_dump(mode="json")
    row[PRES]["choices"] = ["Name", "City", "Email"]
    state.rounds[0] = InterviewRound.model_validate(row)


@pytest.mark.parametrize(
    "change",
    ["swap", "rename", "question", "new_round", "question_id", "version", "undo", "mode", "label"],
)
async def test_stale(tmp_path, change):
    handler, engine, request, path = await open_question(tmp_path)
    sid = request["session_id"]
    data = json.loads(path.read_bytes())
    row = data["rounds"][0]
    if change == "undo":
        writer = (await engine.load_state(sid)).value
        original = writer.rounds[0]
        swap(writer)
        assert (await engine.save_state(writer)).is_ok
        writer.rounds[0] = original
        assert (await engine.save_state(writer)).is_ok
    else:
        if change == "swap":
            row[PRES]["choices"] = ["Name", "City", "Email"]
        elif change == "rename":
            row[PRES]["choices"][2] = "Region"
        elif change == "question":
            row["question"] = row[PRES]["question"] = "Which columns to hide?"
        elif change == "new_round":
            row["timestamp"] = "2020-01-01T00:00:00Z"
        elif change == "question_id":
            row["question_id"] = "other"
        elif change == "version":
            data["persistence_revision"] = "another-version"
        elif change == "mode":
            row[PRES]["multi_select"] = True
        elif change == "label":
            row[PRES]["direct_input_label"] = "Type your answer"
        path.write_text(json.dumps(data))
    before = path.read_bytes()
    rejected = await handler.handle({**request, **SINGLE})
    assert rejected.is_err and "select again" in str(rejected.error)
    assert path.read_bytes() == before and engine.llm_adapter.complete.await_count == 1
    assert (await engine.load_state(sid)).value.rounds[0].user_response is None


@pytest.mark.parametrize(
    "multi,payload,expected",
    [
        (False, SINGLE, EMAIL),
        (
            True,
            {"selected_first_choices": [2, 1]},
            '[from-user] Selected options (JSON): ["Email", "Name"]',
        ),
        (
            True,
            {"selected_first_choices_text": "b,a"},
            '[from-user] Selected options (JSON): ["Email", "Name"]',
        ),
        (True, {"selected_first_choices": []}, "[from-user] Selected options (JSON): []"),
        (True, {"selected_first_choices_text": "-"}, "[from-user] Selected options (JSON): []"),
    ],
)
async def test_legacy_and_current(tmp_path, multi, payload, expected):
    handler, engine, request, path = await open_question(tmp_path, multi)
    session = {"session_id": request["session_id"]}
    for bad in ({}, {KEY: 1}, {KEY: ""}, {KEY: "wrong"}):
        before = path.read_bytes()
        result = await handler.handle({**session, **payload, **bad})
        assert result.is_err and "select again" in str(result.error)
        assert before == path.read_bytes()
    data = json.loads(path.read_bytes())
    data.pop("persistence_revision")
    path.write_text(json.dumps(data))
    displayed = (await handler.handle(session)).value.meta
    assert displayed[KEY] != request[KEY]
    data["updated_at"] = "2020-01-01T00:00:00Z"
    path.write_text(json.dumps(data))
    assert (await handler.handle({**session, KEY: displayed[KEY], **payload})).is_ok
    assert (await engine.load_state(session["session_id"])).value.rounds[
        0
    ].user_response == expected


async def test_cancel_edit_and_literal(tmp_path):
    handler, engine, request, path = await open_question(tmp_path)
    session = {"session_id": request["session_id"]}
    writer = (await engine.load_state(session["session_id"])).value
    swap(writer)  # abandon an unsaved edit
    before = path.read_bytes()
    assert (await handler.handle(session)).value.meta[KEY] == request[KEY]
    assert before == path.read_bytes()
    assert (await handler.handle({**session, "answer": "2"})).is_ok
    assert json.loads(path.read_bytes())["rounds"][0]["user_response"] == "2"


@pytest.mark.parametrize("after", [False, True])
async def test_edit_at_commit(tmp_path, monkeypatch, after):
    handler, engine, request, path = await open_question(tmp_path)
    sid = request["session_id"]
    writer = (await engine.load_state(sid)).value
    swap(writer)
    commit = interview._write_interview_snapshot
    reached, release = threading.Event(), threading.Event()

    def barrier(file_path, revision, content):
        state = json.loads(content)
        if len(state["rounds"]) != 1 or state["rounds"][0]["user_response"] != EMAIL:
            return commit(file_path, revision, content)
        if after:
            saved = commit(file_path, revision, content)
        reached.set()
        assert release.wait(10)
        return saved if after else commit(file_path, revision, content)

    monkeypatch.setattr(interview, "_write_interview_snapshot", barrier)
    task = asyncio.create_task(handler.handle({**request, **SINGLE}))
    try:
        assert await asyncio.to_thread(reached.wait, 10)
        edit = await engine.save_state(writer)
        assert edit.is_err == after
        at_barrier = path.read_bytes()
    finally:
        release.set()
    outcome = await asyncio.wait_for(task, 10)
    assert outcome.is_ok == after
    first = (await engine.load_state(sid)).value.rounds[0]
    assert first.user_response == (EMAIL if after else None)
    assert engine.llm_adapter.complete.await_count == 1 + int(after)
    if not after:
        assert "select again" in str(outcome.error)
        assert path.read_bytes() == at_barrier
        assert first.first_question_presentation.choices[1] == "City"


async def test_sdk(tmp_path):
    from mcp import Client
    from mcp.server import MCPServer

    from ouroboros.mcp.server.adapter import MCPServerAdapter

    handler, engine, start = setup_handler(tmp_path)
    server = MCPServerAdapter(name="choice-test")
    server.register_tool(handler)
    with patch.object(MCPServer, "run_stdio_async", new=AsyncMock()):
        await server.serve(transport="stdio")
    async with Client(server._mcp_server, mode="auto") as client:
        assert (await client.list_tools()).tools[0].input_schema["properties"][KEY][
            "type"
        ] == "string"
        shown = await client.call_tool("ouroboros_interview", start)
        sid = shown.meta["session_id"]
        answer = await client.call_tool(
            "ouroboros_interview", {"session_id": sid, KEY: shown.meta[KEY], **SINGLE}
        )
        assert not answer.is_error
    assert (await engine.load_state(sid)).value.rounds[0].user_response == EMAIL


async def test_parallel_answers_on_one_handler(tmp_path, monkeypatch):
    handler, engine, request, path = await open_question(tmp_path)
    original = InterviewEngine.load_state
    both = asyncio.Barrier(2)

    async def concurrent_read(self, interview_id):
        result = await original(self, interview_id)
        await both.wait()
        return result

    monkeypatch.setattr(InterviewEngine, "load_state", concurrent_read)
    good, stale = await asyncio.wait_for(
        asyncio.gather(
            handler.handle({**request, **SINGLE}),
            handler.handle({**request, KEY: "stale", "selected_first_choice": 3}),
        ),
        timeout=10,
    )
    assert good.is_ok and stale.is_err and "select again" in str(stale.error)
    assert json.loads(path.read_bytes())["rounds"][0]["user_response"] == EMAIL
    assert engine.llm_adapter.complete.await_count == 2


async def test_edit_cancelled_after_replace(tmp_path, monkeypatch):
    handler, engine, request, path = await open_question(tmp_path)
    writer = (await engine.load_state(request["session_id"])).value
    swap(writer)
    commit = interview._write_interview_snapshot
    reached, release = threading.Event(), threading.Event()

    def pause_after_replace(*args):
        saved = commit(*args)
        reached.set()
        assert release.wait(10)
        return saved

    monkeypatch.setattr(interview, "_write_interview_snapshot", pause_after_replace)
    edit = asyncio.create_task(engine.save_state(writer))
    try:
        assert await asyncio.to_thread(reached.wait, 10)
        edit.cancel()
    finally:
        release.set()
    with pytest.raises(asyncio.CancelledError):
        await edit
    before = path.read_bytes()
    assert json.loads(before)["rounds"][0][PRES]["choices"][1] == "City"
    result = await handler.handle({**request, **SINGLE})
    assert result.is_err and "select again" in str(result.error)
    assert before == path.read_bytes()


async def test_metadata_save_advances_version(tmp_path):
    handler, engine, request, path = await open_question(tmp_path)
    sid = request["session_id"]
    writer = (await engine.load_state(sid)).value
    assert (await engine.save_state(writer)).is_ok
    before = path.read_bytes()
    assert (await handler.handle({**request, **SINGLE})).is_err
    assert before == path.read_bytes()
    fresh = (await handler.handle({"session_id": sid})).value.meta
    assert fresh[KEY] != request[KEY]
    assert (await handler.handle({**request, KEY: fresh[KEY], **SINGLE})).is_ok
    assert json.loads(path.read_bytes())["rounds"][0]["user_response"] == EMAIL
