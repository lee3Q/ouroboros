"""Offline stdio lifecycle probe for the locked MCP 2.3.0 profile (Linux)."""

import asyncio
from collections import defaultdict
from contextlib import closing
from importlib.metadata import version
import json
import os
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve()
SERVER = sys.argv[1:] == ["server"]
TOOL = "ouroboros_job_result"
CANCEL = "notifications/cancelled"
RELEASE = "notifications/fixture/release"
CLOSE = "notifications/fixture/close"
CASES = ["normal", "wrong", "cancel", "timeout", "late", "peer", "close1", "close2"]


def offline(root):
    os.chdir(root)
    os.environ.clear()
    os.environ.update(HOME=str(root), PATH=str(root), DO_NOT_TRACK="1", LANG="C.UTF-8")
    if not SERVER:
        for name in ("claude", "codex"):
            stub = root / name
            stub.write_text("#!/bin/sh\nexit 93\n")
            stub.chmod(0o700)
            assert subprocess.run([name], check=False).returncode == 93

    def guard(event, args):
        if (
            event == "subprocess.Popen"
            and not SERVER
            and args[1] == [sys.executable, "-I", str(HERE), "server"]
        ):
            return
        if event in {
            "socket.connect",
            "socket.sendto",
            "socket.getaddrinfo",
            "os.system",
            "subprocess.Popen",
            "os.exec",
            "os.posix_spawn",
            "os.fork",
        } or (event == "socket.__new__" and args[1] != socket.AF_UNIX):
            with open("blocked", "a") as log:
                print(event, file=log)
            raise PermissionError(event)

    sys.addaudithook(guard)
    for check in (lambda: socket.socket(socket.AF_INET), lambda: subprocess.run(["codex"])):
        try:
            check()
        except PermissionError:
            continue
        raise AssertionError("guard failed")
    assert version("mcp") == version("mcp-types") == "2.3.0"


def mark(*parts):
    with open("events", "a") as log:
        print(json.dumps(parts), file=log)


def events():
    return [json.loads(line) for line in Path("events").read_text().splitlines()]


async def signal(*parts):
    while list(parts) not in events():
        await asyncio.sleep(0.005)  # Poll a positive signal, never infer absence by delay.


def barriers(store):
    from mcp.shared.jsonrpc_dispatcher import JSONRPCDispatcher as Dispatcher

    gates = defaultdict(asyncio.Event)
    handle = Dispatcher._handle_request
    notify = Dispatcher._dispatch_notification
    write = Dispatcher._write_result
    late = set()
    controls = {}
    contexts = {}
    read = store.get_events_after

    async def after_read(aggregate_type, aggregate_id, *args, **kwargs):
        rows = await read(aggregate_type, aggregate_id, *args, **kwargs)
        if aggregate_type == "job" and aggregate_id in contexts:
            dctx = contexts.pop(aggregate_id)
            rid = dctx.request_id
            key = aggregate_id.removeprefix("job_")
            assert [event.type for event in rows[0]] == ["mcp.job.created", "mcp.job.completed"]
            mark("read", rid, key)
            await dctx.progress(1, 2, key)
            if key not in ("normal", "late"):
                try:
                    await gates[rid].wait()
                except asyncio.CancelledError:
                    mark("interrupted", rid)
                    raise
        return rows

    store.get_events_after = after_read

    def notification(self, msg, *args, **kwargs):
        result = notify(self, msg, *args, **kwargs)
        if msg.method == CANCEL:
            mark("cancel", msg.params["requestId"])
        if msg.method == RELEASE:
            gates[msg.params["id"]].set()
        if msg.method == CLOSE:
            mark("closing")
            os._exit(0)  # Only this fixture server. Simulate abrupt EOF.
        return result

    async def request(self, req, dctx, scope, on_request):
        if req.method != "tools/call":
            return await handle(self, req, dctx, scope, on_request)
        key = req.params["arguments"]["job_id"].removeprefix("job_")
        mark("request", key, req.id, req.params["_meta"]["progressToken"])

        contexts["job_" + key] = dctx
        if key == "normal":
            controls["id"] = req.id
        if key == "wrong":
            # Replay a known good body under an unissued ID on the real pipe.
            await write(self, "unused-id", controls["body"])
        if key == "late":
            late.add(req.id)
        await handle(self, req, dctx, scope, on_request)
        mark("settled", req.id, dctx.cancel_requested.is_set())

    async def writing(self, request_id, result):
        if request_id == controls.get("id"):
            controls["body"] = result
        if request_id in late:
            mark("writing", request_id)
            await gates[request_id].wait()
        await write(self, request_id, result)

    Dispatcher._dispatch_notification = notification
    Dispatcher._handle_request = request
    Dispatcher._write_result = writing


async def serve():
    mark("pid", os.getpid())
    sys.path.insert(0, str(HERE.parents[2] / "src"))
    from ouroboros.observability.logging import configure_logging

    configure_logging()
    from ouroboros.events.base import BaseEvent
    from ouroboros.mcp.server.adapter import create_ouroboros_server
    from ouroboros.persistence.event_store import EventStore

    seed = not Path("jobs.db").exists()
    store = EventStore("sqlite+aiosqlite:///jobs.db")
    await store.initialize()
    barriers(store)
    try:
        if seed:
            for key in CASES:
                for kind, data in [
                    ("created", {"job_type": "auto", "status": "queued"}),
                    (
                        "completed",
                        {"status": "completed", "result_text": "result/" + key, "is_error": False},
                    ),
                ]:
                    await store.append(
                        BaseEvent(
                            type="mcp.job." + kind,
                            aggregate_type="job",
                            aggregate_id="job_" + key,
                            data=data,
                        )
                    )
        server = create_ouroboros_server(
            event_store=store, project_dir=Path.cwd(), durable_jobs=False
        )
        await server.serve()
    finally:
        await store.close()


def snapshot():
    with closing(sqlite3.connect("file:jobs.db?mode=ro", uri=True)) as db:
        assert db.execute("pragma integrity_check").fetchone() == ("ok",)
        return list(db.iterdump())


def check(key, result):
    assert result["isError"] is False
    assert result["content"] == [{"type": "text", "text": "result/" + key}], result
    meta = result["_meta"]
    assert meta["job_id"] == "job_" + key and meta["status"] == "completed"
    assert meta["is_terminal"] is True and meta["result_available"] is True
    assert meta["lifecycle_status"] == "completed" and meta["status_category"] == "terminal"


def check_response(key, expected_id, response):
    rid, outcome = response
    assert rid == expected_id, (rid, expected_id)
    check(key, outcome)


async def exercise(client, fresh):
    from mcp.shared.exceptions import MCPError
    from mcp_types import CONNECTION_CLOSED, REQUEST_TIMEOUT

    await client.list_tools()  # Prime SDK schema cache before tracking tool responses.
    dispatcher = client.session._dispatcher
    resolve = dispatcher._resolve_pending
    received = []
    late_seen = asyncio.Event()
    progress = []
    ids = {}
    tasks = {}

    def observe(rid, outcome):
        received.append((rid, outcome))
        resolve(rid, outcome)
        if rid == ids.get("late"):
            late_seen.set()

    dispatcher._resolve_pending = observe

    async def start(key):
        ready = asyncio.Event()

        async def report(value, total, message):
            progress.append((key, value, total, message))
            ready.set()

        tasks[key] = asyncio.create_task(
            client.call_tool(
                TOOL,
                {"job_id": "job_" + key},
                progress_callback=report,
                read_timeout_seconds=1 if key == "timeout" else None,
            )
        )
        await ready.wait()
        row = [r for r in events() if r[:2] == ["request", key]][-1]
        rid = row[2]
        assert row[3] == rid and rid not in ids.values()
        assert ["read", rid, key] in events()
        ids[key] = rid
        return rid

    async def finish(key):
        result = await tasks[key]
        check(key, result.model_dump(mode="json", by_alias=True, exclude_none=True))
        await signal("settled", ids[key], False)

    async def abandon(key):
        tasks[key].cancel()
        try:
            await tasks[key]
        except asyncio.CancelledError:
            return
        raise AssertionError("caller cancellation lost")

    async def error(key, code):
        try:
            await tasks[key]
        except MCPError as exc:
            assert exc.code == code
            return
        raise AssertionError("expected MCP error")

    await start("normal")
    await finish("normal")
    check_response("normal", ids["normal"], received[0])
    before = snapshot()
    if fresh:
        reread = await start("cancel")
        await dispatcher.notify(RELEASE, {"id": reread})
        await finish("cancel")
    else:
        wrong = await start("wrong")
        injected = received.pop(1)
        check_response("normal", "unused-id", injected)
        try:
            check_response("normal", wrong, injected)
        except AssertionError:
            print("negative control: wrong response ID rejected")
        else:
            raise AssertionError("wrong response ID accepted")
        assert wrong in dispatcher._pending and not tasks["wrong"].done()
        await dispatcher.notify(CANCEL, {"requestId": "unused-id"})
        await signal("cancel", "unused-id")
        await dispatcher.notify(RELEASE, {"id": wrong})
        await finish("wrong")

        peer = await start("peer")
        for key in ("cancel", "timeout", "late"):
            rid = await start(key)
            if key == "late":
                await signal("writing", rid)
            if key == "timeout":
                await error(key, REQUEST_TIMEOUT)
            else:
                await abandon(key)
            await signal("cancel", rid)
            if key == "late":
                await dispatcher.notify(RELEASE, {"id": rid})
                await signal("settled", rid, False)
                await late_seen.wait()
                assert rid not in dispatcher._pending and peer in dispatcher._pending
            else:
                await signal("interrupted", rid)
                await signal("settled", rid, True)
            assert not tasks["peer"].done()
        await dispatcher.notify(RELEASE, {"id": peer})
        await finish("peer")
        for key in ("close1", "close2"):
            await start(key)
        await dispatcher.notify(CLOSE, {})
        await signal("closing")
        for key in ("close1", "close2"):
            await error(key, CONNECTION_CLOSED)
        assert [r[1] for r in events() if r[0] == "cancel"] == [
            "unused-id",
            ids["cancel"],
            ids["timeout"],
            ids["late"],
        ]
    expected = ["normal", "cancel"] if fresh else ["normal", "wrong", "late", "peer"]
    for key, response in zip(expected, received, strict=True):
        check_response(key, ids[key], response)
    assert progress == [(key, 1, 2, key) for key in ids], progress
    assert not dispatcher._pending
    assert snapshot() == before
    print("fresh" if fresh else "first", ids, "responses", expected)
    return before


async def run():
    from mcp.client import Client
    from mcp.client.stdio import StdioServerParameters

    original = None
    for fresh in (False, True):
        Path("events").write_text("")
        params = StdioServerParameters(command=sys.executable, args=["-I", str(HERE), "server"])
        try:
            async with asyncio.timeout(30), Client(params) as client:
                current = await exercise(client, fresh)
        finally:
            for row in events():
                if row[0] == "pid":
                    assert not Path(f"/proc/{row[1]}").exists(), "unreaped server"
        assert sum(row[0] == "pid" for row in events()) == 1
        if fresh:
            assert current == original
        else:
            original = current
    assert Path("blocked").read_text().splitlines() == ["socket.__new__", "subprocess.Popen"] * 3
    print("PASS: SQLite unchanged, guards verified, both children reaped")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    if SERVER:
        offline(Path.cwd())
        asyncio.run(serve())
    else:
        with tempfile.TemporaryDirectory() as directory:
            offline(Path(directory))
            asyncio.run(run())
