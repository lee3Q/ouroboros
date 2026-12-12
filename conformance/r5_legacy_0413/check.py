"""Compare a replay to the published observations, ignoring volatile digest values."""

from collections import Counter
import json
from pathlib import Path
import sys


def read(path):
    rows = {}
    for line in Path(path).read_text().splitlines():
        row = json.loads(line)
        name = row.pop("id")
        assert name not in rows, name
        a, b = row.pop("bytes")
        row["unchanged"] = a == b
        if "submission" in row:
            start = row.pop("submission")
            row["options_edited"] = start != b
            row["persisted"] = row.pop("final") != start
        rows[name] = row
    return rows


reference = read(Path(__file__).with_name("observed.jsonl"))
actual = read(sys.argv[1]) if len(sys.argv) > 1 else reference
assert len(reference) == 69 and actual.keys() == reference.keys()
for name, row in actual.items():
    assert row == reference[name], (name, row)
    if name.startswith("18/"):
        assert row == actual["18+10/" + name[3:]], name
    case = name.split("/")[-1]
    if case in {"pending", "stale", "revision", "renew", "broken"} or name.endswith(
        "/multi/changed"
    ):
        assert row["unchanged"] and row["cli"] == "", name
    if case in {"stale", "revision"}:
        assert row["persisted"] and row["accepted"] and "City" in row["history"][0][1], name
    if case in {"pending", "renew"}:
        assert row["persisted"] and "Email" in row["history"][0][1], name
    if case in {"cancel", "finish", "same", "unbound"}:
        assert row["history"][1][1] == "Email" and not row["unchanged"], name
    if row["errors"]:
        print(name, ", ".join(row["errors"]))
print(len(actual), "rows,", Counter(k.split("/")[-1] for k, v in actual.items() if v["errors"]))
