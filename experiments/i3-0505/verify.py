"""Check stored observations or compare with a complete fresh run."""

import json
from pathlib import Path
import sys

if not __debug__:
    raise SystemExit("Enable assertions")
h = Path(__file__).resolve().parent


def rows(path, prefix=""):
    return [
        json.loads(s.removeprefix(prefix))
        for s in path.read_text().splitlines()
        if s.startswith(prefix)
    ]


caps = (h / "caps.txt").read_text().splitlines()
assert caps == [
    "CAP 4000 2 1 False",
    "CAP 4000 3 1 True",
    "CAP 4001 2 0 False",
    "CAP 4001 3 0 False",
]
pair = rows(h / "pair.jsonl")
receipts = rows(h / "receipts.jsonl")
if len(sys.argv) > 1:
    t = Path(sys.argv[1])
    assert pair == rows(t / "base.log", "PAIR ") + rows(t / "plus.log", "PAIR ")
    assert receipts == rows(t / "newlog", "I3=")
    assert caps == [
        x for x in (t / "caplog").read_text().splitlines() if x.startswith("CAP ")
    ]
    for file in ("caplog", "origlog", "base.log", "plus.log", "newlog", "units"):
        assert (t / file).read_text().strip().endswith("CLI attempts 0")
    orig = (t / "origlog").read_text()
    for marker in (
        "cap-2 1 0 cohesive failed",
        "cap-3 1 0 cohesive cohesive",
        "[234, 16, 48, 4]",
        "current OK",
        "5 OK",
        "19 OK",
    ):
        assert marker in orig, marker
    print("Fresh replay matches")
assert len(pair) == 14
for arm, expected in [("current", False), ("5", True)]:
    items = {n: ok for a, n, _, ok in pair if a == arm}
    assert len(items) == 7 and set(items.values()) == {expected}
    print(arm, sum(items.values()), "/ 7 files correct")
r = {x["case"]: x for x in receipts}
assert len(r) == len(receipts) == 11
assert r["found"]["file_sha256"] == r["miss"]["file_sha256"]
assert r["found"]["outputs"] == r["miss"]["outputs"]
for k in ("4001", "32001"):
    assert r[k]["dispatch"] == 0 and "unverified" in r[k]["error"]
    print(k, r[k]["error"])
for k in (
    "withdraw",
    "restore",
    "3999",
    "4000",
    "31999",
    "32000",
    "found",
    "miss",
    "nel",
):
    x = r[k]
    assert (
        x["order"] == "RWRWR" and x["success"] and x["cli"] == 0 and x["dispatch"] == 1
    )
    assert x["original"] == (k != "nel")
    assert x["file_ok"] == (k not in ("found", "miss", "nel"))
    assert x["record"]["final_recheck"] == ("found" if k == "found" else "clean")
    assert x["verification"] == (
        "executed_unverified" if k == "found" else "evaluation_enqueued"
    )
    assert x["stage1"] == ([] if k == "found" else [True])
    print(k, "file", x["file_ok"], x["record"]["final_recheck"], x["verification"])
assert r["nel"]["outputs"][-1][-1] == "A B"
