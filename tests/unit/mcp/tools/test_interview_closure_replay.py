"""Replay scripted provider output against the MCP interview closure gate (#3005).

Only the provider is scripted. Count questions issued by the handler, excluding
the atomic planner's unused next question on the turn that closes the interview.
These are fixtures for the score policy, not estimates of model behavior.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from ouroboros.bigbang.interview import InterviewEngine, InterviewState
from ouroboros.core.types import Result
from ouroboros.events.base import BaseEvent
from ouroboros.mcp.tools.authoring_handlers import InterviewHandler
from ouroboros.persistence.event_store import EventStore, sqlite_database_url

GOAL = "Build an offline CSV export tool."
AUDIENCE = "Who will use it?"
SUCCESS = "How should we verify the export?"
PRIVACY = "May the CSV contain email addresses?"
RECHECK = "Which email policy should apply?"
EXCLUDE = "Exclude all email addresses."
UNDECIDED = "Email policy is undecided."


def _plan(question: str, constraints: float) -> str:
    return json.dumps(
        {
            "next_question": question,
            "goal_clarity_score": 0.95,
            "goal_clarity_justification": "The user and output are known.",
            "constraint_clarity_score": constraints,
            "constraint_clarity_justification": "Check how the export handles email.",
            "success_criteria_clarity_score": 0.95,
            "success_criteria_clarity_justification": "The row count can be checked.",
        }
    )


async def _replay(
    tmp_path: Path, answers: tuple[str, ...], replies: list[str]
) -> tuple[InterviewState, list[BaseEvent]]:
    adapter = SimpleNamespace(
        complete=AsyncMock(side_effect=[Result.ok(SimpleNamespace(content=r)) for r in replies])
    )
    engine = InterviewEngine(llm_adapter=adapter, state_dir=tmp_path, model="synthetic")
    database_url = sqlite_database_url(tmp_path / "events.sqlite")
    store = EventStore(database_url)
    handler = InterviewHandler(interview_engine=engine, llm_adapter=adapter, event_store=store)
    try:
        started = await handler.handle({"initial_context": GOAL, "cwd": str(tmp_path)})
        assert started.is_ok and not started.value.is_error, started
        session_id = started.value.meta["session_id"]
        for answer in answers:
            result = await handler.handle({"session_id": session_id, "answer": answer})
            assert result.is_ok and not result.value.is_error, result
    finally:
        await handler.close()
        await store.close()

    # Read back the durable events after closing the writer.
    reader = EventStore(database_url, read_only=True)
    try:
        await reader.initialize()
        events = await reader.replay("interview", session_id)
    finally:
        await reader.close()
    return (await engine.load_state(session_id)).value, events


@pytest.mark.parametrize(
    ("privacy_answers", "constraints", "expected_verdicts", "expected_streaks"),
    [
        pytest.param(
            (EXCLUDE, EXCLUDE),
            (0.95, 0.95),
            ("qualified", "passed"),
            (1, 2),
            id="answered-constraint-repeated-for-stability",
        ),
        pytest.param(
            (UNDECIDED, UNDECIDED),
            (0.60, 0.60),
            ("floors_unmet", "floors_unmet"),
            (0, 0),
            id="missing-constraint-below-floor",
        ),
        # The same retraction falls on opposite sides of the score gate.
        # An optimistic provider at the floor can close with privacy still
        # unresolved. This captures the risk of relying on scores alone.
        pytest.param(
            (EXCLUDE, "Correction: " + UNDECIDED),
            (0.95, 0.649),
            ("qualified", "floors_unmet"),
            (1, 0),
            id="retracted-constraint-just-below-floor-resets-streak",
        ),
        pytest.param(
            (EXCLUDE, "Correction: " + UNDECIDED),
            (0.95, 0.65),
            ("qualified", "passed"),
            (1, 2),
            id="optimistic-score-at-floor-closes-despite-retraction",
        ),
    ],
)
async def test_interview_closure_replay(
    tmp_path: Path,
    privacy_answers: tuple[str, str],
    constraints: tuple[float, float],
    expected_verdicts: tuple[str, str],
    expected_streaks: tuple[int, int],
) -> None:
    answers = ("Analysts.", "One row per record.", *privacy_answers)
    replies = [
        AUDIENCE,
        SUCCESS,
        PRIVACY,
        _plan(PRIVACY, constraints[0]),
        _plan(RECHECK, constraints[1]),
    ]
    state, events = await _replay(tmp_path, answers, replies)
    questions = [item.question for item in state.rounds]
    emitted = [e for e in events if e.type == "interview.response.emitted"]
    completed = [e for e in events if e.type == "interview.completed"]
    assert not state.is_brownfield
    assert len(emitted) == len(questions)
    # The same exact repeat is redundant in the first case, still unresolved
    # in the second and reveals a retraction in the last two.
    assert questions[:4] == [AUDIENCE, SUCCESS, PRIVACY, PRIVACY]
    assert questions[4:] == ([] if state.is_complete else [RECHECK])
    assert [item.user_response for item in state.rounds if item.user_response] == list(answers)
    snapshots = [
        e.data["closure"]
        for e in events
        if e.type in {"interview.response.emitted", "interview.completed"}
    ]
    assert [s["verdict"] for s in snapshots] == ["unscored"] * 3 + list(expected_verdicts)
    assert [s["answered_rounds"] for s in snapshots] == list(range(5))
    assert tuple(s["streak"] for s in snapshots[-2:]) == expected_streaks
    # All traces cross the aggregate threshold. The constraint floor still matters.
    assert all(s["ambiguity_score"] <= 0.2 for s in snapshots[-2:])
    assert state.is_complete is (expected_verdicts[-1] == "passed")
    assert len(completed) == int(state.is_complete)
