"""Extend the pinned public N2 fixture, including its pre-import CLI/socket guard."""

import asyncio
from contextlib import closing
import json
import resource
import sqlite3
import sys

# Observe the unit fixture's read-only Git probe before N2 denies all subprocesses.
git_probes = []


def observe(name, args):
    if (
        name == "subprocess.Popen"
        and args[0] == "git"
        and args[1] == ["git", "rev-parse", "--git-common-dir"]
    ):
        git_probes.append(name)


sys.addaudithook(observe)
import n2  # noqa: E402

if sys.argv[2] == "tests":
    import pytest

    code = pytest.main(sys.argv[3:])
    print("Blocked attempts", n2.blocked, "Git registry probes", len(git_probes))
    assert n2.blocked == git_probes and not (n2.root / "attempt").exists()
    sys.exit(code)


def sparse(n, _kind):
    keys = seed(n, "mixed")
    with closing(sqlite3.connect(n2.path)) as db, db:
        db.executemany(
            "INSERT INTO events VALUES(?, 'execution', 'unrelated', ?, '{}', ?, NULL)",
            (
                ("u" + i, n2.event if int(i) % 2 else "other", ts)
                for i, _, _, _, ts in n2.fixture(99000, "mixed")
            ),
        )
    return keys


async def measure():
    rev, count, kind, page = sys.argv[1:]
    n = int(count)
    if kind in ("upgrade", "fresh"):
        from writes import lifecycle

        result = await lifecycle(n, kind)
    else:
        if kind == "sparse":
            n2.seed = sparse
        result = await n2.run(n, kind, int(page))
        assert result["exact"] and result["cancel"]
    assert not n2.blocked and not (n2.root / "attempt").exists()
    result.update(
        rev=rev,
        python=sys.version.split()[0],
        sqlite=sqlite3.sqlite_version,
        sa=n2.sa.__version__,
        aio=n2.aiosqlite.__version__,
        blocked=n2.blocked,
        rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
    )
    print(json.dumps(result, separators=(",", ":")), flush=True)


seed = n2.seed
asyncio.run(measure())
