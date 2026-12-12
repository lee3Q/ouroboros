"""Contract tests for an explicitly opted-in human review."""

from unittest.mock import AsyncMock, Mock

import pytest
import yaml

from ouroboros.bigbang.interview import InterviewState, InterviewStatus
from ouroboros.bigbang.session_seed import build_session_context_seed
from ouroboros.core.seed import Seed
from ouroboros.core.types import Result
from ouroboros.mcp.tools.approval_manifest import digest
from ouroboros.mcp.tools.authoring_handlers import GenerateSeedHandler


def row(key, kind, text, decision="approve", slot=None):
    return {
        "source_id": "host." + key,
        "slot": slot or key,
        "kind": kind,
        "text": text,
        "decision": decision,
    }


@pytest.fixture
def request_data():
    state = InterviewState(
        interview_id="demo",
        status=InterviewStatus.COMPLETED,
        ambiguity_score=0.04,
        initial_context="Obsolete goal.",
    )
    generated = build_session_context_seed(
        {"goal": "Obsolete goal.", "constraints": ["Old."], "acceptance_criteria": ["Old check."]}
    ).seed
    handler = GenerateSeedHandler(
        interview_engine=Mock(load_state=AsyncMock(return_value=Result.ok(state))),
        seed_generator=Mock(generate=AsyncMock(return_value=Result.ok(generated))),
        llm_adapter=Mock(),
        agent_runtime_backend="codex",
    )
    args = {
        "session_id": "demo",
        "client_gates": ["seed_ready_acceptance_guard", "restate_goal_approved"],
        "approval_manifest": {
            "version": "v1",
            "approved_constraint_count": 0,
            "snapshot": digest(state),
            "human_decision": "approve_complete",
            "entries": [
                {
                    "source_id": "initial",
                    "slot": "initial",
                    "kind": "history",
                    "text": state.initial_context,
                    "decision": "archive",
                },
                row("g", "goal", "New goal."),
                row("ac", "criterion", "It opens."),
                row("old", "constraint", "Old.", "withdraw", "format"),
                row("guess", "assumption", "Guess.", "reject"),
            ],
        },
    }
    return handler, args, state


@pytest.mark.parametrize("restore", [False, True])
async def test_withdraw_all_or_explicitly_restore(request_data, restore):
    handler, args, state = request_data
    before = state.model_dump_json()
    if restore:
        args["approval_manifest"]["approved_constraint_count"] = 1
        args["approval_manifest"]["entries"].insert(
            0, row("new", "constraint", "Old.", slot="format")
        )
    result = await handler.handle(args)
    assert result.is_ok
    text = result.value.content[0].text
    seed = Seed.from_dict(yaml.safe_load(text.split("--- Seed YAML ---\n")[1]))
    assert seed.constraints == seed.sourced_scope.constraints == (("Old.",) if restore else ())
    assert seed.goal == "New goal." and seed.sourced_scope.acceptance_criteria == ("It opens.",)
    assert "Guess." not in text and "Obsolete" not in text and "Old check" not in text
    assert state.model_dump_json() == before
    handler.seed_generator.generate.assert_not_awaited()
    handler.interview_engine.save_state.assert_not_called()


@pytest.mark.parametrize(
    "bad",
    [
        None,
        [],
        {},
        {"version": "v2"},
        {"approved_constraint_count": 1},
        {"approved_constraint_count": False},
        {"human_decision": True},
        {"human_decision": "pending"},
        {"snapshot": "stale"},
        {"entries": []},
        {"extra": 1},
        {"entries": [row("a", "constraint", "X.")]},
    ],
)
async def test_invalid_sheet_holds(request_data, bad):
    handler, args, _ = request_data
    if isinstance(bad, dict) and bad:
        args["approval_manifest"].update(bad)
    else:
        args["approval_manifest"] = bad
    assert (await handler.handle(args)).is_err
    handler.seed_generator.generate.assert_not_awaited()


@pytest.mark.parametrize(
    "extra",
    [
        row("x", "constraint", "Remove one of A or B.", "pending"),
        row("x", "constraint", " "),
        row("x", "assumption", "Guess."),
        row("x", "history", "Old."),
        row("old", "constraint", "Duplicate."),
        row("x", "goal", "Another goal."),
        row("x", "constraint", "Conflicting.", slot="g"),
    ],
)
async def test_unsettled_or_malformed_row(request_data, extra):
    handler, args, _ = request_data
    args["approval_manifest"]["entries"].append(extra)
    assert (await handler.handle(args)).is_err


@pytest.mark.parametrize(
    "changes",
    [
        {"force": True},
        {"approved_constraints": ["Old."]},
        {"session_context": {}},
        {"client_gates": []},
        {"session_id": "other"},
        {"ambiguity_score": 0},
    ],
)
async def test_disallow_mixed_requests(request_data, changes):
    handler, args, _ = request_data
    assert (await handler.handle(args | changes)).is_err


@pytest.mark.parametrize("change", ["plugin", "high", "missing", "open", "stale"])
async def test_readiness(request_data, change):
    handler, args, state = request_data
    if change == "plugin":
        handler.agent_runtime_backend = "opencode"
        handler.opencode_mode = "plugin"
    elif change == "open":
        state.status = InterviewStatus.IN_PROGRESS
    elif change == "stale":
        state.initial_context = "Changed."
    else:
        state.ambiguity_score = 0.3 if change == "high" else None
    if change != "stale":
        args["approval_manifest"]["snapshot"] = digest(state)
    assert (await handler.handle(args)).is_err
    handler.seed_generator.generate.assert_not_awaited()


async def test_legacy_is_still_additive(request_data):
    handler, args, _ = request_data
    schema = handler.definition.to_input_schema()
    assert schema["properties"]["approval_manifest"]["type"] == "object"
    assert "approval_manifest" not in schema.get("required", [])
    del args["approval_manifest"]
    result = await handler.handle(args | {"approved_constraints": ["New."]})
    assert yaml.safe_load(result.value.content[0].text.split("--- Seed YAML ---\n")[1])[
        "constraints"
    ] == ["Old.", "New."]


@pytest.mark.parametrize("change", ["omit", "tamper", "unknown", "padded"])
async def test_verbatim_review_sources(request_data, change):
    handler, args, _ = request_data
    rows = args["approval_manifest"]["entries"]
    if change == "omit":
        rows.pop(0)
    elif change == "tamper":
        rows[0]["text"] = "Other."
    elif change == "unknown":
        rows[1]["source_id"] = "round.999"
    else:
        rows[2]["text"] = " padded "
    assert (await handler.handle(args)).is_err
