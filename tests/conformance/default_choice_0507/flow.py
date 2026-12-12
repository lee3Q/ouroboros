"""Offline stdio probe. Run via the choice_revision_0445 offline launcher."""

import asyncio
import json
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

KEY = "first_question_revision"
PRES = "first_question_presentation"
TOOL = "ouroboros_interview"
CHOICES = ["Name", "Email", "City"]


def require_offline():
    try:
        with socket.socket():
            raise RuntimeError("Run through offline.py")
    except PermissionError:
        pass


async def serve(multi):
    class ResultMessage:
        is_error = False

    def options(extra_args=None, **kwargs):
        return SimpleNamespace(extra_args=extra_args, **kwargs)

    async def query(*, prompt, options):
        assert "strict-mcp-config" in options.extra_args
        with Path("queries").open("a") as stream:
            stream.write("Q")
        message = ResultMessage()
        message.result = json.dumps(
            {
                "question": "Which columns to export?",
                "choices": CHOICES,
                "multi_select": multi,
                "direct_input_label": "Other",
            }
        )
        if Path("queries").stat().st_size > 1:
            message.result = "Which channel?"
        yield message

    sys.modules["claude_agent_sdk"] = SimpleNamespace(ClaudeAgentOptions=options, query=query)
    sys.modules["claude_agent_sdk._errors"] = SimpleNamespace(MessageParseError=ValueError)
    from ouroboros.mcp.server.adapter import create_ouroboros_server

    server = create_ouroboros_server(llm_backend="claude_code", runtime_backend="claude")
    await server.serve(transport="stdio")


async def run(root, case):
    from mcp import Client
    from mcp.client.stdio import StdioServerParameters

    from ouroboros.bigbang.interview import InterviewEngine, InterviewRound

    multi = case.endswith("multi")
    before = case.startswith("before")
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).resolve()), "serve", str(int(multi))],
        cwd=root,
        env={
            "HOME": str(root),
            "PYTHONPATH": os.environ["PYTHONPATH"],
            "PYTHONDONTWRITEBYTECODE": "1",
        },
    )
    async with Client(params, mode="auto") as client:
        schema = next(t.input_schema for t in (await client.list_tools()).tools if t.name == TOOL)
        assert (KEY in schema["properties"]) != before
        if not before:
            assert KEY not in schema.get("required", [])
            assert schema["properties"][KEY]["type"] == "string"
        shown = await client.call_tool(
            TOOL,
            {
                "initial_context": "Export a roster",
                "structured_first_question": True,
                "multi_select_first_question": multi,
                "cwd": str(root),
            },
        )
        assert not shown.is_error, shown
        assert shown.meta[PRES]["choices"] == CHOICES
        sid = shown.meta["session_id"]
        session = {"session_id": sid}
        engine = InterviewEngine(
            llm_adapter=None, state_dir=root / ".ouroboros" / "data", model="synthetic"
        )
        path = engine.state_dir / f"interview_{sid}.json"
        state = (await engine.load_state(sid)).value
        old = {"selected_first_choices": [2, 1]} if multi else {"selected_first_choice": 2}
        calls = root / "queries"
        if case == "session":
            # Duplicate every identity component except the session ID.
            other = "interview_20000101_000000"
            clone = engine.state_dir / f"interview_{other}.json"
            data = json.loads(path.read_bytes())
            data["interview_id"] = other
            clone.write_text(json.dumps(data))
            snapshot = clone.read_bytes()
            displayed = await client.call_tool(TOOL, {"session_id": other})
            assert displayed.meta[PRES] == shown.meta[PRES]
            assert displayed.meta[KEY] != shown.meta[KEY]
            rejected = await client.call_tool(
                TOOL, {"session_id": other} | old | {KEY: shown.meta[KEY]}
            )
            assert rejected.is_error and "select again" in str(rejected)
            assert clone.read_bytes() == snapshot
            # A file carrying the original ID under another path must also fail.
            clone.write_bytes(path.read_bytes())
            rejected = await client.call_tool(
                TOOL, {"session_id": other} | old | {KEY: shown.meta[KEY]}
            )
            assert rejected.is_error and "select again" in str(rejected)
            assert clone.read_bytes() == path.read_bytes()
        if case.startswith(("before", "swap", "undo", "question")):
            original = state.rounds[0]
            row = state.rounds[0].model_dump(mode="json")
            row[PRES]["choices"] = ["Name", "City", "Email"]
            if case == "question":
                row[PRES]["choices"] = CHOICES
                row["question"] = row[PRES]["question"] = "Which columns to hide?"
            state.rounds[0] = InterviewRound.model_validate(row)
            if case == "undo":
                assert (await engine.save_state(state)).is_ok
                state.rounds[0] = original
            assert (await engine.save_state(state)).is_ok
        if before:
            result = await client.call_tool(TOOL, session | old)
            expected = "City"
        elif case in ("text", "literal"):
            expected = "2" if case == "literal" else "Send it by email"
            result = await client.call_tool(TOOL, session | {"answer": expected})
        else:
            snapshot = path.read_bytes()
            for selection in [old, {"selected_first_choices_text": "2,1"}]:
                error = await client.call_tool(TOOL, session | selection)
                assert error.is_error and "select again" in str(error), error
                assert path.read_bytes() == snapshot
            token = shown.meta[KEY]
            if case.startswith(("swap", "undo", "question")):
                error = await client.call_tool(TOOL, session | old | {KEY: token})
                assert error.is_error and "select again" in str(error), error
                assert path.read_bytes() == snapshot
                fresh = await client.call_tool(TOOL, session)
                assert (
                    fresh.meta[PRES]["choices"]
                    == state.rounds[0].first_question_presentation.model_dump(mode="json")[
                        "choices"
                    ]
                )
                assert fresh.meta[PRES]["question"] == state.rounds[0].question
                assert path.read_bytes() == snapshot
                assert fresh.meta[KEY] != token
                token = fresh.meta[KEY]
                if case.startswith("swap"):
                    old = (
                        {"selected_first_choices": [3, 1]}
                        if multi
                        else {"selected_first_choice": 3}
                    )
            assert calls.read_text() == "Q"
            result = await client.call_tool(TOOL, session | old | {KEY: token})
            expected = "Email"
        assert not result.is_error, result
        first = (await engine.load_state(sid)).value.rounds[0]
        print(case, first.user_response, flush=True)
        assert calls.read_text() == "QQ"
        if multi:
            assert first.user_response == "[from-user] Selected options (JSON): " + json.dumps(
                [expected, "Name"]
            )
            assert list(first.first_question_selected_indices) == old["selected_first_choices"]
        else:
            assert first.user_response == (
                expected if case in ("text", "literal") else "[from-user] " + expected
            )


if __name__ == "__main__":
    require_offline()
    if sys.argv[1:2] == ["serve"]:
        asyncio.run(serve(bool(int(sys.argv[2]))))
    else:
        for case in sys.argv[1:] or [
            "swap",
            "swap_multi",
            "normal",
            "normal_multi",
            "text",
            "literal",
            "session",
            "undo",
            "question",
        ]:
            with TemporaryDirectory() as tmp:
                asyncio.run(run(Path(tmp), case))
