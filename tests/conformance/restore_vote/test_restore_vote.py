"""Two successful plays with real snapshots and scripted session output.

PICK_PROMPT requests one position or zero. PR #13 additionally documents
two explicit spellings. The second prompt swaps positions. Only (2, 1)
authorizes restoration. Each row fixes both parser outputs, the number
of comparisons and the expected surviving round before running the pass.
"""

from pathlib import Path

import pytest

from ouroboros.orchestrator import completion_pass
from tests.unit.orchestrator.test_completion_pass import (
    FIXED,
    _app,
    _complete,
    _Factory,
    _Player,
    _rewrites,
)

# (raw replies, parsed positions, comparisons, surviving round)
DOCUMENTED = {
    "restore": (("2", "1"), (2, 1), 2, 1),
    "named": (("Version 2.", "Version 1."), (2, 1), 2, 1),
    "explained": (
        ("2 - version 2 beats version 1", "1 - version 1 beats version 2"),
        (2, 1),
        2,
        1,
    ),
    "same-position": (("2", "2"), (2, 2), 2, 2),
    "latest-first": (("1",), (1,), 1, 2),
    "neither-first": (("0",), (0,), 1, 2),
    "neither-swapped": (("2", "0"), (2, 0), 2, 2),
}

# Unsupported or missing output has no authority. Never score these as
# documented answers, even when the final line alone looks decisive.
BOUNDARY = {
    "quoted": (("2", '"1"\n2'), (2, 0), 2, 2),
    "quoted-reversed": (("2", '"2"\n1'), (2, 0), 2, 2),
    "first-quote": (('"2"\n1', "1"), (0, 1), 1, 2),
    "example": (("2", "Example: 1\nFinal: 2"), (2, 0), 2, 2),
    "nested": (("2", '{"example":{"pick":1},"final":2}'), (2, 0), 2, 2),
    "nested-reversed": (("2", '{"example":{"pick":2},"final":1}'), (2, 0), 2, 2),
    "yes-no": (("2", "> YES\nNO"), (2, 0), 2, 2),
    "no-yes": (("2", "> NO\nYES"), (2, 0), 2, 2),
    "yes-example": (("2", "Example: YES\nFinal: NO"), (2, 0), 2, 2),
    "yes-json": (("2", '{"example":{"vote":"YES"},"final":"NO"}'), (2, 0), 2, 2),
    "no-json": (("2", '{"example":{"vote":"NO"},"final":"YES"}'), (2, 0), 2, 2),
    "tie": (("2", "Version 1 and version 2 are tied. 0"), (2, 0), 2, 2),
    "empty": (("2", ""), (2, 0), 2, 2),
    "truncated": (("2", "1 - version"), (2, 0), 2, 2),
    "duplicate": (("2", "1\n1"), (2, 0), 2, 2),
    "conflict": (("2", "1\n2"), (2, 0), 2, 2),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("case", [*DOCUMENTED, *BOUNDARY])
async def test_restore_vote(tmp_path: Path, case: str) -> None:
    replies, expected, count, kept = (DOCUMENTED | BOUNDARY)[case]
    app = _app(tmp_path)
    page = app / "index.html"
    style = app / "styles.css"
    style.write_bytes(b"body{}")
    original = page.read_bytes()
    factory = _Factory([*FIXED, *replies])
    factory.actions[3] = _rewrites(app, index__html="<p>new</p>", styles__css=None)
    result = await _complete(
        factory, working_dir=app, browser_finder=lambda: "/unused", player=_Player()
    )
    record = result.meta["completion_pass"]
    prompts = [call["prompt"] for call in factory.calls[len(FIXED) :]]
    for prompt, order in zip(prompts, ((2, 1), (1, 2)), strict=False):
        for position, number in enumerate(order, 1):
            assert (
                f"Version {position}, its screenshots in order: "
                f".ouroboros/playtest/round-{number}/01-shot.png"
            ) in prompt
    actual = (
        tuple(completion_pass.parse_pick(reply) for reply in replies),
        len(prompts),
        record["last_round"],
        record["kept_round"],
        page.read_bytes(),
        style.read_bytes() if style.exists() else None,
    )
    assert actual == (
        expected,
        count,
        2,
        kept,
        original if kept == 1 else b"<p>new</p>",
        b"body{}" if kept == 1 else None,
    )
