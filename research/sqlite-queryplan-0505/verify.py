"""Verify records and isolate WHERE vs ORDER BY using the recorded SQL."""

from collections import defaultdict
from contextlib import closing
import json
import sqlite3
import sys
from statistics import median

from bench import seed, path, stats, blocked, root

groups = defaultdict(list)
for line in open(sys.argv[1]):
    r = json.loads(line)
    groups[r["kind"], r["n"], r["rev"]].append(r)
    assert not r["blocked"] and not r["dup"] and not r["end"]
    if r["n"] > 3:
        assert r["cancel"] and len(r["samples"]) == 4
        for q in r["samples"].values():
            assert len(q["raw"]) == 20 and any("TEMP B-TREE" in p for p in q["plan"])
    if r["rev"] == "parent" and r["kind"] != "current":
        assert r["missing"] > 0 and not r["exact"]
    else:
        assert r["exact"] and r["tie"] == ["00000001"] and r["desc"]
assert len(groups) == 14
for key, rows in groups.items():
    assert len(rows) == (1 if key[1] == 3 else 3)
    if key[1] == 3:
        print(key, rows[0]["count"])
        continue
    print(
        key,
        median(r["replay_ms"] for r in rows),
        max(r["rss_kib"] for r in rows),
        {
            name: stats([v for r in rows for v in r["samples"][name]["raw"]])
            for name in rows[0]["samples"]
        },
    )

for kind, n in [("mixed", 1000), ("mixed", 10000), ("mixed", 100000), ("current", 10000)]:
    keys = seed(n, kind)
    expected = [i for _, i in keys]
    # The untyped extra event is at time zero, strictly before the deep cursor.
    deep = expected[n * 9 // 10 + 1 : n * 9 // 10 + 51]
    pages = {"latest": expected[-1:], "first": expected[:50], "deep": deep, "untyped": deep}
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        for rev in ("parent", "n1"):
            for name, want in pages.items():
                q = groups[kind, n, rev][0]["samples"][name]
                got = [row[0] for row in db.execute(q["sql"], q["args"])]
                assert (got == want) == (kind == "current" or rev == "n1" or name == "latest"), (
                    kind,
                    n,
                    rev,
                    name,
                )
    path.unlink()

for kind in ["mixed", "current"]:
    seed(10000, kind)
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True)) as db:
        for where in ("parent", "n1"):
            for order in ("parent", "n1"):
                a, b = [groups[kind, 10000, v][0]["samples"]["deep"] for v in (where, order)]
                sql = (
                    a["sql"].split(" ORDER BY ")[0] + " ORDER BY " + b["sql"].split(" ORDER BY ")[1]
                )
                args = (
                    a["args"][: (-4 if where == "n1" else -2)]
                    + b["args"][(-4 if order == "n1" else -2) :]
                )
                ticks = 0

                def step():
                    global ticks
                    ticks += 1
                    return 0

                db.set_progress_handler(step, 100)
                ids = [row[0] for row in db.execute(sql, args)]
                db.set_progress_handler(None, 0)
                print(kind, where, order, ticks, ids == [f"{i:08}" for i in range(9001, 9051)])
    path.unlink()
assert not blocked and not (root / "attempt").exists()
