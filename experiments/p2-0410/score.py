"""Independent closed-world checks, including known nonconformance."""

import json
from pathlib import Path
import sys

import yaml

if not __debug__:
    raise RuntimeError("Assertions required")
root = Path(sys.argv[1])
f = json.loads(Path("cases.json").read_text())
table = [
    "# Offline results",
    "",
    "|Case|Path|3135|Seed|Runner|Review|Fix|Recheck|Repair|Record|File|Blind|",
    "|---|---|---|---|---|---|---|---|---|---|---|---|",
]
counts = [0, 0, 0, 0]


def check(rules, history, unmarked):
    flags = []
    if f["keep"].rstrip(".") not in [x.rstrip(".") for x in rules]:
        flags.append("M")
    if any(old in rules for old in turns[:-1] if old != turns[-1]):
        flags.append("R")
    if mode != "ledger" and not set(active).issubset(rules):
        flags.append("M")
    if quotes:
        if pin == "19":
            if history != turns[:-1] or rules[-1:] != turns[-1:]:
                flags.append("M")
            if history:
                flags.append("H")
        else:
            if unmarked != turns:
                flags.append("M")
            if unmarked:
                flags.append("U")
    return "".join(dict.fromkeys(flags)) or "OK"


for name, vote, turns, active, fields in f["cases"]:
    path = root / name
    if vote == "hold":
        assert not path.exists()
        table.append("|" + name + "|HOLD|" + "–|" * 10)
        continue
    for pin in ["5", "19"]:
        entries = json.loads((path / f"{pin}.json").read_text())
        assert [e["value"] for e in entries] == [f["keep"]] + turns
        assert [e["status"] for e in entries[1:]] == ["weak"] * (len(turns) - 1) + ["confirmed"]
        for file in sorted(path.glob(pin + "-*.json")):
            mode = file.stem.split("-")[1]
            quotes = mode == "ledger" or "+" in mode
            data = json.loads(file.read_text())
            doc = yaml.safe_load(data["seed"])
            assert f["goal"] in data["task"]
            scope = doc["sourced_scope"]
            rules = scope["constraints"].copy()
            history = []
            unmarked = []
            for reply in doc.get("requester_answers", []):
                decisions = reply.get("decisions", [])
                if not decisions:
                    unmarked.append(reply["answer"])
                else:
                    d = decisions[0]
                    assert d["round_number"] == d["revision"] == len(history) + 1
                    (history if d["status"] == "weak" else rules).append(reply["answer"])
            marks = [check(rules, history, unmarked)]
            prev = None
            prev_reply = None
            for i, c in enumerate(data["calls"]):
                assert c["before"] == prev and f["goal"] in c["prompt"]
                if i in (1, 3):
                    assert c["before"] == c["after"]
                if i in (2, 4):
                    assert prev_reply in c["prompt"]
                prev_reply = c["reply"]
                prev = c["after"]
                marks.append(check(c["rules"], c["history"], c["unmarked"]))
                counts[0] += 1
            stale = mode.startswith("raw") and turns[0] not in active
            legacy = mode == "ledger" and pin == "5"
            for m in marks:
                assert ("R" in m) == stale
                assert ("M" in m) == (legacy and name == "restore")
                assert ("U" in m) == legacy
                assert ("H" in m) == (quotes and pin == "19" and len(turns) > 1)
            integ = "–"
            if mode != "ledger":
                text = (path / (mode.split("+")[0] + ".txt")).read_text()
                assert all(x in text for x in [f["keep"]] + active)
                assert (turns[0] in text) == (turns[0] in active or stale)
                integ = "R" if stale else "OK"
            assert data["file_ok"] == (
                prev == dict(title="ready", frame="ready", sync="offline", **fields)
            )
            assert data["file_ok"] == (
                not stale and not (legacy and name in ("withdraw", "replace", "partial", "alias"))
            )
            counts[1] += not data["file_ok"]
            counts[2] += 1
            counts[3] += "blind_ok" in data

            def verdict(k):
                return ("pass" if data[k] else "FAIL") if k in data else "–"

            record = data["record"]
            row = [
                name,
                "[" + file.stem + "](./" + name + "/" + file.name + ")",
                integ,
                *marks,
                *(["–"] * (6 - len(marks))),
                record.get("repair", record["status"]),
                verdict("file_ok"),
                verdict("blind_ok"),
            ]
            table.append("|" + "|".join(row) + "|")
assert counts == [234, 16, 48, 4], counts
(root / "matrix.md").write_text("\n".join(table) + "\n")
print("calls, file failures, paths, blind:", counts)
