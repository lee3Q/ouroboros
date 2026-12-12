"""Check paired results, summarize samples, and replay recorded SQL on boundary rows."""

from collections import defaultdict
from contextlib import closing
import json
from math import ceil
from pathlib import Path
import sqlite3
from statistics import median
import sys


def percentiles(values):
    xs = sorted(values)
    return [round(xs[ceil(p * len(xs)) - 1], 3) for p in (0.50, 0.95)]


def boundary(sample, size):
    # Isolate a split tie at the 90% lower bound and the inclusive final key.
    index = size * 9 // 10
    args = sample["args"]
    stamps = [arg for arg in args if isinstance(arg, str) and len(arg) == 26 and arg[4] == "-"]
    low, high = stamps[0], stamps[-1]
    assert low.endswith(".000000") and high.endswith(".000002")
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute(
            "CREATE TABLE events(id TEXT, aggregate_type TEXT, aggregate_id TEXT,"
            "event_type TEXT, payload JSON, timestamp TIMESTAMP, consensus_id TEXT)"
        )
        db.executemany(
            "INSERT INTO events VALUES(?, 'execution', 'run', ?, '{}', ?, NULL)",
            [
                (f"{i:08}", "execution.ac.attempt_judged", stamp)
                for i, stamp in [
                    (index, low),
                    (index + 1, low[:19]),
                    (index + 2, low),
                    (size - 1, high),
                    (size, high),
                ]
            ],
        )
        ids = [r[0] for r in db.execute(sample["sql"], args)]
        assert ids == [f"{i:08}" for i in (index + 1, index + 2, size - 1)]


groups = defaultdict(list)
for line in Path(sys.argv[1]).read_text().splitlines():
    row = json.loads(line)
    assert row["exact"] and not row["blocked"]
    groups[row["kind"], row["n"]].append(row)
assert len(groups) == 7
for key, group in groups.items():
    assert [r["rev"] for r in group] == ["before", "after", "after", "before", "before", "after"]
    assert len({r["bytes"] for r in group}) == 1
    for rev in ("before", "after"):
        rows = [r for r in group if r["rev"] == rev]
        print(*key, rev, rows[0]["bytes"], max(r["rss_kib"] for r in rows))
        if "indexes" in rows[0]:
            assert all(r["indexes"] == group[0]["indexes"] for r in rows)
            assert all(len(r["append_ms"]) == 100 for r in rows)
            print(
                "init",
                [median(xs) for xs in zip(*(r["init_ms"] for r in rows), strict=True)],
                "append",
                percentiles(x for r in rows for x in r["append_ms"]),
                "probe",
                rows[0]["probe_bytes"],
                median(r["probe_ms"] for r in rows),
            )
            continue
        for r in rows:
            assert r["cancel"] and r["desc"] and not r["dup"] and not r["missing"]
            assert r["count"] == key[1] and not r["end"] and r["tie"] == ["00000001"]
            for name, sample in r["samples"].items():
                assert len(sample["raw"]) == 20
                if name in ("deep", "untyped"):
                    boundary(sample, key[1])
        print(
            "replay",
            median(r["replay_ms"] for r in rows),
            "VM/100",
            rows[0]["samples"]["deep"]["vm100"],
            {
                name: percentiles(x for r in rows for x in r["samples"][name]["raw"])
                for name in ("first", "deep", "latest", "untyped")
            },
        )

if len(sys.argv) > 2:
    controls = [json.loads(line) for line in Path(sys.argv[2]).read_text().splitlines()]
    assert [(r["kind"], r["rev"]) for r in controls] == [
        (kind, rev) for kind in ("mixed", "current") for rev in ("parent", "before", "after")
    ]
    for r in controls:
        fails = r["kind"] == "mixed" and r["rev"] == "parent"
        assert r["count"] == (2 if fails else 3) and r["exact"] != fails
        assert not r["blocked"] and not r["dup"]
    print("Three-row controls passed")
