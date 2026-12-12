"""Only reviewed, retained changes may advance to automatic evaluation."""

import pytest

from ouroboros.mcp.tools.run_evaluate_chain import is_evaluable_run_result
from ouroboros.mcp.types import ContentType, MCPContentItem, MCPToolResult

QUOTED = 'Documentation quotes "repair_failed", "review_failed" and "final_recheck": "found".'
FIXED = {"status": "fixed", "recheck": "clean", "regressions": []}
REPAIRED = {
    "status": "fixed",
    "recheck": "found",
    "regressions": ["wrong color"],
    "repair": "repaired",
    "final_recheck": "clean",
    "final_regressions": [],
}


def _run(status="completed", text=QUOTED, **meta):
    return MCPToolResult(
        content=(MCPContentItem(type=ContentType.TEXT, text=text),),
        is_error=status == "failed",
        meta={"status": status, **meta},
    )


@pytest.mark.parametrize("status", ["completed", "failed"])
def test_legacy_evidence_and_quoted_diagnostics(status):
    assert is_evaluable_run_result(_run(status))
    assert not is_evaluable_run_result(_run(status, " \n"))
    assert not is_evaluable_run_result(_run(status, completion_pass={"status": "review_failed"}))


@pytest.mark.parametrize("status", ["cancelled", "timed_out", "paused", None, []])
def test_nonterminal_or_invalid_status(status):
    assert not is_evaluable_run_result(_run(status))


@pytest.mark.parametrize(
    "record",
    [{"status": "clean"}, FIXED, REPAIRED, {**FIXED, "final_recheck": "clean"}],
)
def test_clean_review_or_verified_repair(record):
    assert is_evaluable_run_result(_run(completion_pass=record))


@pytest.mark.parametrize(
    "record",
    [
        None,
        [],
        "clean",
        {},
        {"status": []},
        {"status": "cancelled"},
        {"status": "timeout"},
        {"status": "clean", "defects": 1},
        {"status": "clean", "visible_defects": ["missing button"]},
        {"status": "clean", "playtest": "look_failed"},
        {"status": "clean", "replay_2_defects": ["unresolved"]},
        {"status": "clean", "replay_3": "play_failed"},
        {"status": "fixed"},
        {**FIXED, "replay_3": "play_failed"},
        {**FIXED, "kept_round": 1, "last_round": 2},
        {**REPAIRED, "recheck": "recheck_failed"},
        {**REPAIRED, "replay_3": "play_failed"},
        {**FIXED, "status": "fix_failed"},
        {**FIXED, "recheck": "recheck_failed"},
        {**FIXED, "recheck": "found"},
        {**FIXED, "regressions": ["unresolved"]},
        {**FIXED, "repair": "repaired"},
        {**FIXED, "replay_2": "found"},
        {**FIXED, "put_back": "failed"},
        {**REPAIRED, "repair": "repair_failed"},
        {**REPAIRED, "final_recheck": "found"},
        {**REPAIRED, "final_recheck": "recheck_failed"},
        {**REPAIRED, "final_recheck": "cancelled"},
        {**REPAIRED, "final_recheck": "timeout"},
        {**REPAIRED, "final_recheck": None},
        {**REPAIRED, "final_recheck": {}},
        {**REPAIRED, "final_regressions": ["still broken"]},
        {**REPAIRED, "final_regressions": None},
    ],
)
def test_incomplete_or_inconsistent_review(record):
    assert not is_evaluable_run_result(_run(text="done", completion_pass=record))
