"""Offline CSV exporter interview. Only SDK query is replaced unless noted.

Run from the repository root with the Claude extra and dev dependencies::

    uv sync --frozen --extra claude --group dev
    .venv/bin/python tests/run_interview_ledger_offline.py

On Linux with libseccomp, compare the same fixture against the pre-planner source::

    base=$(mktemp -d)
    git archive 56031c30e54848989f0c82ffcad9a10101e189be src | tar -x -C "$base"
    PYTHONPATH="$base/src" .venv/bin/python tests/run_interview_ledger_offline.py

The atomic question and score share one returned result. Record it before
parsing, even on rejection. A cancelled call without a returned result adds
nothing. Calibration has no stateful completion. A correction is another
answer and never reverses previous usage. Preserve opaque state, ledger and
event extensions across saves, including metadata on an empty ledger.

To observe the original omission, run test_resume_and_replay with this file
against the revision before the ledger was introduced. The question succeeds but the restored state
lacks usage_ledger. With the ledger, two identical calls contribute 0.125
each even when the first terminal frame and persisted event are replayed.
All amounts are synthetic. The engine records returned results in memory.
Call save_state on the same state to keep them, including after errors.
Old readers ignore the extension and drop it if they rewrite the file.
"""

import asyncio
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from ouroboros.bigbang.interview import InterviewEngine, InterviewState
from ouroboros.core.types import Result
from ouroboros.providers.claude_code_adapter import ClaudeCodeAdapter

ZERO = {"input_tokens": 0, "output_tokens": 0}
COUNTS = {"input_tokens": 10, "output_tokens": 4, "cache_read_input_tokens": 20}
QUESTION = "Which file should the exporter save?"


def terminal(cost=0.125, usage=COUNTS, text=QUESTION, subtype="success"):
    sdk = pytest.importorskip("claude_agent_sdk")
    return sdk.ResultMessage(
        subtype=subtype,
        duration_ms=1,
        duration_api_ms=1,
        is_error=subtype != "success",
        num_turns=1,
        session_id="private-session",
        usage=usage,
        total_cost_usd=cost,
        result=text,
    )


def offline(monkeypatch, tmp_path, *attempts):
    sdk = pytest.importorskip("claude_agent_sdk")
    pending = iter(attempts)

    async def query(**kwargs):
        for frame in next(pending):
            if isinstance(frame, BaseException):
                raise frame
            yield frame

    monkeypatch.setattr(sdk, "query", query)
    return InterviewEngine(ClaudeCodeAdapter(), tmp_path, model="claude-sonnet-4-6")


async def checkpoint(engine, state):
    path = (await engine.save_state(state)).unwrap()
    assert "private-session" not in path.read_text()
    return (await engine.load_state(state.interview_id)).unwrap()


async def test_resume_and_replay(monkeypatch, tmp_path):
    last = terminal()
    engine = offline(monkeypatch, tmp_path, [last, last], [last])
    state = (await engine.start_interview("Build a CSV exporter")).unwrap()
    question = (await engine.ask_next_question(state)).unwrap()
    assert question == QUESTION
    state = await checkpoint(engine, state)
    assert state.rounds == []
    (first,) = state.usage_ledger.events
    assert first.usage == {**COUNTS, "total_tokens": 34}
    assert first.total_cost_usd == 0.125
    state.usage_ledger.record(first)
    assert (await engine.record_response(state, "sales.csv", question)).is_ok
    assert (await engine.ask_next_question(state)).unwrap() == question
    restored = await checkpoint(engine, state)
    assert restored.rounds[0].user_response == "sales.csv"
    ledger = restored.usage_ledger
    assert len({e.event_id for e in ledger.events}) == len(ledger.events) == 2
    assert ledger.known_cost_usd == 0.25
    assert not ledger.has_unknown_cost


async def test_legacy_zero_and_missing(monkeypatch, tmp_path):
    engine = offline(
        monkeypatch,
        tmp_path,
        [terminal(0.0, ZERO)],
        [terminal(None, None)],
        [terminal(None, {"total_tokens": 7})],
        [terminal(0.125, None)],
    )
    path = engine._state_file_path("legacy")
    path.write_text(json.dumps({"interview_id": "legacy", "initial_context": "Export CSV"}))
    state = (await engine.load_state("legacy")).unwrap()
    state = await checkpoint(engine, state)
    assert "usage_ledger" not in json.loads(path.read_text())
    for _ in range(4):
        assert (await engine.ask_next_question(state)).is_ok
    ledger = (await checkpoint(engine, state)).usage_ledger
    assert [e.total_cost_usd for e in ledger.events] == [0, None, None, 0.125]
    assert [e.usage for e in ledger.events] == [
        {**ZERO, "total_tokens": 0},
        None,
        {"total_tokens": 7},
        None,
    ]
    assert ledger.known_cost_usd == 0.125 and ledger.has_unknown_cost


async def test_partial_error_and_cancel(monkeypatch, tmp_path):
    sdk = pytest.importorskip("claude_agent_sdk")
    engine = offline(
        monkeypatch,
        tmp_path,
        [
            sdk.AssistantMessage([sdk.TextBlock(QUESTION)], "offline", usage=COUNTS),
            terminal(subtype="error_max_turns"),
        ],
        [terminal(), ValueError("private-session")],
        [asyncio.CancelledError()],
    )
    state = InterviewState(interview_id="partial")
    assert (await engine.ask_next_question(state)).unwrap() == QUESTION
    assert (await engine.ask_next_question(state)).is_err
    with pytest.raises(asyncio.CancelledError):
        await engine.ask_next_question(state)
    ledger = (await checkpoint(engine, state)).usage_ledger
    assert [e.outcome for e in ledger.events] == ["length", "error"]
    assert ledger.known_cost_usd == 0.25
    assert [e.usage["total_tokens"] for e in ledger.events] == [34, 34]


@pytest.mark.parametrize("known", [True, False])
async def test_json_retry_one_result(monkeypatch, tmp_path, known):
    engine = offline(
        monkeypatch,
        tmp_path,
        [terminal() if known else terminal(None, None)],
        [terminal(0.25, ZERO, '{"ok":true}')],
    )
    state = InterviewState(interview_id="retry")
    # Opt into JSON on the prepared request. Normal questions use free text.
    request = engine.prepare_next_question(state).unwrap()
    config = replace(request.config, response_format={"type": "json_object"})
    monkeypatch.setattr(
        InterviewEngine,
        "prepare_next_question",
        lambda _self, _state: Result.ok(replace(request, config=config)),
    )
    assert (await engine.ask_next_question(state)).unwrap() == '{"ok":true}'
    (event,) = (await checkpoint(engine, state)).usage_ledger.events
    assert event.total_cost_usd == (0.375 if known else None)
    assert event.usage == ({**COUNTS, "total_tokens": 34} if known else None)


async def test_rejected_output_and_panel_fallback(monkeypatch, tmp_path):
    engine = offline(monkeypatch, tmp_path, *[[terminal()] for _ in range(5)])
    state = InterviewState(
        interview_id="panel", ambiguity_breakdown={"goal_clarity": {"clarity_score": 0.2}}
    )
    assert (await engine.ask_structured_first_question(state)).is_err
    engine.question_candidate_panel = True
    # Three invalid candidates, then one free-text fallback.
    assert (await engine.ask_next_question(state)).unwrap() == QUESTION
    ledger = (await checkpoint(engine, state)).usage_ledger
    assert len(ledger.events) == 5
    assert ledger.known_cost_usd == 0.625


async def test_serialized_replay_and_conflict(tmp_path):
    # Product double for content-only adapters, independent of the optional SDK.
    adapter = SimpleNamespace(
        complete=AsyncMock(return_value=Result.ok(SimpleNamespace(content=QUESTION)))
    )
    engine = InterviewEngine(adapter, tmp_path, model="offline")
    state = InterviewState(interview_id="replay")
    assert (await engine.ask_next_question(state)).is_ok
    state = await checkpoint(engine, state)
    assert state.usage_ledger.has_unknown_cost and state.usage_ledger.known_cost_usd == 0
    payload = json.loads(state.model_dump_json())
    events = payload["usage_ledger"]["events"]
    events.append(events[0].copy())
    restored = InterviewState.model_validate_json(json.dumps(payload))
    assert len(restored.usage_ledger.events) == 1
    events[1]["total_cost_usd"] = 1
    with pytest.raises(ValueError, match="Conflicting interview usage"):
        InterviewState.model_validate_json(json.dumps(payload))


async def test_overflow_preserves_individual_reports(monkeypatch, tmp_path):
    engine = offline(monkeypatch, tmp_path, [terminal(1e308)], [terminal(1e308)])
    state = InterviewState(interview_id="overflow")
    for _ in range(2):
        assert (await engine.ask_next_question(state)).is_ok
    ledger = (await checkpoint(engine, state)).usage_ledger
    assert ledger.known_cost_usd is None
    assert not ledger.has_unknown_cost
    assert [event.total_cost_usd for event in ledger.events] == [1e308, 1e308]


async def test_atomic_followup_retry_and_resume(monkeypatch, tmp_path):
    from ouroboros.bigbang.ambiguity import AmbiguityScorer
    from ouroboros.bigbang.turn_planner import InterviewTurnPlanner

    engine = offline(
        monkeypatch,
        tmp_path,
        [terminal(0, ZERO)],
        [terminal(None, None, "invalid")],
        [terminal(text='{"next_question":"Which delimiter?"}')],
        [terminal(), asyncio.CancelledError()],
        [terminal()],
    )
    state = (await engine.start_interview("Build a CSV exporter")).unwrap()
    question = (await engine.ask_next_question(state)).unwrap()
    assert (await engine.record_response(state, "sales.csv", question)).is_ok
    state = await checkpoint(engine, state)
    planner = InterviewTurnPlanner(engine, AmbiguityScorer(engine.llm_adapter, model=engine.model))
    assert (await planner.plan(state)).is_err
    state = await checkpoint(engine, state)
    followup = (await planner.plan(state)).unwrap().question
    assert followup == "Which delimiter?"
    with pytest.raises(asyncio.CancelledError):
        await planner.plan(state)
    state = await checkpoint(engine, state)
    assert [e.total_cost_usd for e in state.usage_ledger.events] == [0, None, 0.125]
    correction = "[from-user] Correction: use orders.csv instead of sales.csv."
    assert (await engine.record_response(state, correction, followup)).is_ok
    assert (await engine.ask_next_question(state)).is_ok
    assert (await engine.save_state(state)).is_ok
    restarted = InterviewEngine(None, tmp_path, model="offline")
    restored = (await restarted.load_state(state.interview_id)).unwrap()
    assert "orders.csv" in restored.rounds[-1].user_response
    ledger = restored.usage_ledger
    assert len({event.event_id for event in ledger.events}) == len(ledger.events) == 4
    assert ledger.known_cost_usd == 0.25 and ledger.has_unknown_cost


@pytest.mark.parametrize("recorded", [False, True])
async def test_resave_extensions(monkeypatch, tmp_path, recorded):
    engine = offline(monkeypatch, tmp_path, [terminal()])
    state = (await engine.start_interview("Build a CSV exporter")).unwrap()
    if recorded:
        assert (await engine.ask_next_question(state)).is_ok
    path = (await engine.save_state(state)).unwrap()
    raw = json.loads(path.read_text())
    raw["future_state"] = {"items": [0, None]}
    ledger = raw.setdefault("usage_ledger", {"events": []})
    ledger["future_ledger"] = "v2"
    if recorded:
        ledger["events"][0]["future_event"] = False
        ledger["events"].append(ledger["events"][0].copy())
    path.write_text(json.dumps(raw))
    state = (await engine.load_state(state.interview_id)).unwrap()
    state = await checkpoint(engine, state)
    assert (await engine.save_state(state)).is_ok
    saved = json.loads(path.read_text())
    assert saved["future_state"] == raw["future_state"]
    assert saved["usage_ledger"] == {**ledger, "events": ledger["events"][:1]}


async def test_public_answer_saves_atomic_usage(monkeypatch, tmp_path):
    from ouroboros.bigbang.interview import InterviewRound
    from ouroboros.mcp.tools.authoring_handlers import InterviewHandler

    engine = offline(
        monkeypatch,
        tmp_path,
        [terminal()],
        [terminal(0.5, text="Which filename?")],
        [terminal(text='{"next_question":"Which delimiter?"}')],
    )
    state = (await engine.start_interview("Build a CSV exporter")).unwrap()
    assert (await engine.record_response(state, "Analysts", "Who uses it?")).is_ok
    assert (await engine.record_response(state, "CSV", "What output?")).is_ok
    question = (await engine.ask_next_question(state)).unwrap()
    state.rounds.append(InterviewRound(round_number=3, question=question))
    state = await checkpoint(engine, state)
    (first,) = state.usage_ledger.events
    store = SimpleNamespace(initialize=AsyncMock(), append=AsyncMock(), close=AsyncMock())
    handler = InterviewHandler(
        interview_engine=engine,
        llm_adapter=engine.llm_adapter,
        data_dir=tmp_path,
        event_store=store,
    )
    try:
        # Calibration loads the session but invokes a stateless rephrase and never saves.
        refined = await handler.handle(
            {"session_id": state.interview_id, "calibration_input": "plain English"}
        )
        assert "Which filename?" in refined.unwrap().text_content
        unchanged = (await engine.load_state(state.interview_id)).unwrap()
        assert unchanged.persistence_revision == state.persistence_revision
        assert unchanged.usage_ledger.events == (first,)
        result = await handler.handle({"session_id": state.interview_id, "answer": "sales.csv"})
        assert "Which delimiter?" in result.unwrap().text_content
    finally:
        await handler.close()
    # No test-side checkpoint after the handler.
    restored = (
        await InterviewEngine(None, tmp_path, model="offline").load_state(state.interview_id)
    ).unwrap()
    assert restored.rounds[2].user_response == "sales.csv"
    previous, followup = restored.usage_ledger.events
    assert previous == first and previous.event_id != followup.event_id
    assert restored.usage_ledger.known_cost_usd == 0.25
