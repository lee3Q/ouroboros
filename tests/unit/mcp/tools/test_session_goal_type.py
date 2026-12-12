"""Only settled text can supply the interview-less goal."""

import pytest

from ouroboros.bigbang.session_seed import GOAL_GAP_QUESTION
from ouroboros.mcp.tools.authoring_handlers import GenerateSeedHandler


@pytest.mark.parametrize("goal", [{"x": 1}, ["x"], 7, True, False, 0, None, "", "  "])
async def test_unsettled_goal_asks_for_text_without_mutating_context(goal):
    context = {"goal": goal, "acceptance_criteria": ["It opens."]}
    result = await GenerateSeedHandler().handle({"session_context": context})

    assert result.is_ok
    assert result.value.meta["status"] == "gap_questions_required"
    assert result.value.meta["gap_questions"] == [GOAL_GAP_QUESTION]
    assert "seed_id" not in result.value.meta
    assert context["goal"] is goal
