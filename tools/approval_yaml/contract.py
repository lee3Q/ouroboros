"""Explicitly run with pytest to compare the approved response to literal inputs."""

import pytest
import yaml

from ouroboros.core.seed import Seed
from tests.unit.mcp.tools.test_approval_manifest import row

pytest_plugins = ["tests.unit.mcp.tools.test_approval_manifest"]


@pytest.mark.parametrize(
    "phrase",
    [
        "A\x85B",
        "A\u2028B",
        "A\u2029B",
        "A  \r\nB",
        """'yes' "null" # : \\N 한글 e\u0301 🌱""",
        "x" * 79 + " \x85 " + "한" * 3917,
        "x" * 3999 + "🌱",
        "x" * 4000 + "끝",
    ],
    ids=["nel", "ls", "ps", "crlf", "quotes", "3999", "4000", "4001"],
)
async def test_approved_yaml_fidelity(request_data, phrase):
    import hashlib
    import json

    from ouroboros.auto.adapters import _extract_seed_yaml

    handler, args, state = request_data
    sheet = args["approval_manifest"]
    goal = f"  {phrase}  "
    constraints = (phrase, "Other.  ", phrase)
    criteria = (phrase, "Check.  \nNext.", phrase)
    sheet["entries"][1:] = [
        row("g", "goal", goal),
        *(row(f"c{i}", "constraint", text) for i, text in enumerate(constraints)),
        *(row(f"a{i}", "criterion", text) for i, text in enumerate(criteria)),
    ]
    sheet["approved_constraint_count"] = len(constraints)
    original = json.dumps(sheet, sort_keys=True, separators=(",", ":"))
    history = state.model_dump_json()
    result = await handler.handle(args)
    assert result.is_ok
    assert result.value.meta["approval_digest"] == hashlib.sha256(original.encode()).hexdigest()
    assert args["approval_manifest"] == json.loads(original)
    assert state.model_dump_json() == history
    doc = yaml.safe_load(_extract_seed_yaml(result.value.content[0].text))
    seed = Seed.model_validate(doc)
    assert Seed.from_dict(doc) == seed
    for source in (seed, seed.sourced_scope):
        assert source.goal == goal
        assert source.constraints == constraints
    assert seed.sourced_scope.acceptance_criteria == criteria
    assert tuple(item.description for item in seed.acceptance_criteria) == criteria


async def test_approval_still_holds_criterion_with_trailing_space(request_data):
    handler, args, _ = request_data
    args["approval_manifest"]["entries"][2]["text"] = "Check.  "
    result = await handler.handle(args)
    assert result.is_err and result.error.error_code == "approval_required"
