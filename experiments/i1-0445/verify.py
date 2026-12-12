"""Check public results in seconds. Optionally compare fresh offline logs."""

import json
from pathlib import Path
import sys

if not __debug__:
    raise SystemExit("Assertions required")

here = Path(__file__).resolve().parent
logs = [Path(p).read_text().splitlines() for p in sys.argv[1:]]
for lines in logs:
    assert lines[0].startswith("preflight OK") and lines[-1] == "unexpected CLI stub calls: 0"
    assert not any("Traceback (most recent call last)" in line for line in lines)
if logs:
    assert any(
        "P2 full diff clean" in lines
        and "calls, file failures, paths, blind: [234, 16, 48, 4]" in lines
        for lines in logs
    )


def load(name, prefix, count):
    expected = [json.loads(line) for line in (here / (name + ".jsonl")).read_text().splitlines()]
    assert len(expected) == count, (name, len(expected))
    if logs:
        actual = [
            json.loads(line.removeprefix(prefix))
            for lines in logs
            for line in lines
            if line.startswith(prefix + "{")
        ]
        assert actual == expected, (name, len(actual))
    return expected


x = load("x1", "", 19)
assert len({row["tree"] for row in x}) == 19
for row in x[:15]:
    b = row["broken"]
    assert b["order"] == "RWRW" and b["at_approval"] and b["transcript"]
    assert b["repair"] == [True, 1.0, "executed_pass"] and b["guard"] == [
        False,
        1.0,
        "executed_fail",
    ]
assert x[13]["pr15_test"] and not x[13]["normal"]["decimal_sales"][0]
assert x[14]["normal"]["decimal_sales"][0]
for row in x[15:]:
    b = row["broken"]
    assert b["order"] == "RWRWR" and b["completion"]["final_recheck"] == "found"
    assert b["file_violation"] and b["enqueue"] == (row["row"] == "C6")
    if "C5" in row["row"]:
        assert row["normal"]["decimal_sales"][0] and not row["normal"]["mixed"][0]

p = load("p2", "P2=", 96)
for aware in (False, True):
    rows = [r for r in p if r["aware"] == aware]
    assert len({r["path"] for r in rows}) == 48 and sum(r["violation"] for r in rows) == 16
    assert sum(r["eligible"] for r in rows) == (32 if aware else 48)

receipts = load("receipts", "I1=", 27)
for rev in ("PR19", "C6", "C7"):
    cases = {r["case"]: r for r in receipts if r["revision"] == rev}
    assert len(cases) == 9
    for case, r in cases.items():
        cancelled = case == "cancel_task"
        assert r["job"] == r["status"] == ("cancelled" if cancelled else "completed")
        assert r["isError"] == cancelled and r["cli"] == int(cancelled)
        assert r["success"] is (None if cancelled else True)
        assert r["violation"] == (case in {"found", "miss"})
        blocked = cancelled or (rev == "C7" and case in {"found", "cancel_record", "timeout"})
        assert r["enqueue"] == bool(r["stage1"]) == (not blocked)
        if not blocked:
            assert r["stage1"]["coverage"] == [True, 1.0, "executed_pass"]
            assert r["stage1"]["created"] == r["violation"]
    assert cases["old"]["record"] is cases["quote"]["record"] is None
    assert cases["timeout"]["record"]["status"] == "review_failed"
    assert cases["cancel_record"]["record"] == {"status": "cancelled"}
    if rev != "PR19":
        assert cases["found"]["record"]["final_recheck"] == "found"
        assert cases["miss"]["record"]["final_recheck"] == "clean"

controls = load("controls", "Control=", 5)
assert [r["queued"] for r in controls[:-1]] == [True, True, False, True]
assert not controls[-1]["eligible"]
print(
    "Matched",
    "fresh logs" if logs else "saved evidence",
    "• X1 14+5 • P2 48×2 • receipts 27 • controls 5",
)
