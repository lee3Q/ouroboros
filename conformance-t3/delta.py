"""Real stdio HUD checks. Run via offline.py from the checkout root."""

import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import sys

if not __debug__ or os.environ.get("T3_OFFLINE") != "1":
    raise SystemExit("Use offline.py")
os.chdir(os.environ["HOME"])
INT_ONLY = sys.argv[1:] == ["--int-only"]
TRACE = Path("trace.json")
URL = "sqlite+aiosqlite:///hud.db"


def guard(event, _args):
    if event in {
        "socket.connect",
        "socket.sendto",
        "socket.getaddrinfo",
        "os.exec",
        "os.system",
        "os.posix_spawn",
        "subprocess.Popen",
    }:
        Path("attempts").touch()
        raise RuntimeError(event)


async def serve():
    sys.addaudithook(guard)
    from ouroboros.observability.logging import configure_logging

    configure_logging()
    from importlib import import_module

    from ouroboros.mcp.server.adapter import create_ouroboros_server
    from ouroboros.persistence.event_store import EventStore

    store = EventStore(URL)
    await store.initialize()
    hud = import_module("ouroboros.mcp.tools.ac_tree_hud_handler")
    handle = hud.ACTreeHUDHandler.handle
    render = hud.render_ac_tree_hud_markdown
    trace = {}

    def observe(**kwargs):
        trace["budget"] = kwargs["max_nodes"]
        return render(**kwargs)

    async def capture(self, arguments):
        trace.clear()
        result = await handle(self, arguments)
        TRACE.write_text(json.dumps(dict(args=arguments, meta=result.value.meta, **trace)))
        return result

    hud.render_ac_tree_hud_markdown = observe
    hud.ACTreeHUDHandler.handle = capture
    server = create_ouroboros_server(event_store=store, project_dir=Path.cwd(), durable_jobs=False)
    try:
        await server.serve()
    finally:
        await store.close()


def rows():
    with closing(sqlite3.connect("file:hud.db?mode=ro", uri=True)) as db:
        return db.execute(
            "select rowid,aggregate_id,event_type,payload from events order by rowid"
        ).fetchall()


async def check():
    from mcp.client import Client
    from mcp.client.stdio import StdioServerParameters

    from ouroboros.events.base import BaseEvent
    from ouroboros.persistence.event_store import EventStore

    store = EventStore(URL)
    await store.initialize()

    async def progress(prefix, key="exec"):
        await store.append(
            BaseEvent(
                type="workflow.progress.updated",
                aggregate_type="execution",
                aggregate_id=key,
                data={
                    "execution_id": key,
                    "total_count": 3,
                    "acceptance_criteria": [
                        {"index": i, "content": f"TOKEN_{prefix}{i}", "status": "pending"}
                        for i in (1, 2, 3)
                    ],
                },
            )
        )

    await store.append(
        BaseEvent(
            type="orchestrator.session.started",
            aggregate_type="session",
            aggregate_id="sess",
            data={
                "execution_id": "exec",
                "seed_id": "seed",
                "start_time": "2026-04-05T12:00:00+00:00",
            },
        )
    )
    await progress("A")
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).resolve()), "child"],
        env=dict(os.environ),
        cwd=Path.cwd(),
    )
    async with Client(params, read_timeout_seconds=30) as client:

        async def request(expected, head, budget=None, **values):
            before = rows()
            args = dict(session_id="sess", **values)
            TRACE.unlink(missing_ok=True)
            response = await client.call_tool("ouroboros_ac_tree_hud", args)
            assert not response.is_error and rows() == before
            trace = json.loads(TRACE.read_text())
            assert json.dumps(trace["args"], sort_keys=True) == json.dumps(args, sort_keys=True)
            meta = trace["meta"]
            text = response.content[0].text
            labels = re.findall(r"TOKEN_[A-Z]\d+", response.model_dump_json())
            assert labels == expected, (args, labels, expected, text)
            assert (
                meta["cursor"] == head
                and type(meta["cursor"]) is int
                and meta["changed"] is bool(expected)
            ), trace
            assert trace.get("budget") == budget and type(trace.get("budget")) is type(budget), (
                trace
            )
            if expected:
                assert "Warning:" not in text and "No AC tree change" not in text
            elif head > 2**63 - 1:
                assert "Warning: unable to render AC tree HUD right now." in text
            else:
                assert text == f"No AC tree change since cursor {int(values['cursor'])}."
            if all(type(v) is not float for v in values.values()):
                print(json.dumps([args, response.model_dump(mode="json"), trace], sort_keys=True))
            return response.model_dump_json(), meta

        async def pair(expected, head, budget=None, **ints):
            result = await request(expected, head, budget, **ints)
            floats = {k: float(v) for k, v in ints.items()}
            if not INT_ONLY:
                assert result == await request(expected, head, budget, **floats)
            return result[1]["cursor"]

        a = ["TOKEN_A1", "TOKEN_A2", "TOKEN_A3"]
        assert [r[0] for r in rows()] == [1, 2]
        default = await request(a, 2, 50)
        assert default == await request(a, 2, 50, cursor=0, max_nodes=50, view="tree")
        await pair([], 2, cursor=2)
        await pair(a[:2], 2, 2, max_nodes=2)
        await pair(a, 2, 50, cursor=1)
        for n in (-1, 0, 1):
            await pair(a[:1], 2, 1, cursor=n, max_nodes=n)
        await pair([], 9, cursor=9)
        await pair(a, 2, 2**63, max_nodes=2**63)
        await pair([], 2**63, cursor=2**63)
        await progress("X", "other")
        await pair([], 2, cursor=2)
        await progress("B")
        assert [r[:2] for r in rows()] == [(1, "sess"), (2, "exec"), (3, "other"), (4, "exec")]
        cursor = await pair(["TOKEN_B1", "TOKEN_B2"], 4, 2, cursor=2, max_nodes=2)
        await pair([], 4, cursor=cursor, max_nodes=2)
        await progress("B")
        await pair([], 5, cursor=cursor)
        await progress("C")
        odd = 2**53 + 1
        with sqlite3.connect("hud.db") as db:
            assert db.execute("update events set rowid=? where rowid=6", (odd,)).rowcount == 1
        assert rows()[-1][0] == odd
        rounded = json.loads("9007199254740993.0")
        assert rounded == odd - 1
        await pair(["TOKEN_C1"], odd, 1, cursor=int(rounded), max_nodes=1)
        await request([], odd, cursor=odd)
        await pair([], odd + 1, cursor=odd + 1)
        print("HUD controls passed", file=sys.stderr)
    await store.close()


asyncio.run(serve() if sys.argv[1:] == ["child"] else check())
