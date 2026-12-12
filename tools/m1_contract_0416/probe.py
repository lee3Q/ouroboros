"""Offline real stdio probe. Run from repository root."""

import asyncio
from contextlib import closing
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tarfile
import tempfile

from jsonschema import Draft202012Validator
from mcp.client import Client
from mcp.client.stdio import StdioServerParameters
from mcp.shared.exceptions import MCPError

HERE = Path(__file__).resolve()
P, B, J, S = "project_status", "brownfield", "job_result", "generate_seed"
GOAL = "공개 표본 🌱"
CTX = {"goal": GOAL, "acceptance_criteria": ["표시된다"]}
MARK = "SYNTHETIC_M1_0416"
CASES = [
    (P, {}, "record"),
    (P, {"limit": 1, "workspace": "패키지"}, "record"),
    (P, {"limit": 0}, "positive"),
    (P, {"limit": 1.5}, "reject"),
    (P, {"limit": 1.0}, "integer_float"),
    (P, {"limit": True}, "reject"),
    (P, {"limit": "1"}, "reject"),
    (P, {"limit": None}, "reject"),
    (P, {"project_dir": ""}, "empty"),
    (P, {"limit": {"nested": MARK}}, "reject"),
    (B, {"action": "scan", "scan_root": "패키지"}, "scan"),
    (B, {"action": "register"}, "path"),
    (B, {"action": "register", "path": "@fixture", "name": "공개", "desc": {"x": MARK}}, "reject"),
    (B, {"action": "register", "path": "@fixture", "name": "공개", "desc": "fixture"}, "register"),
    (B, {"action": "register", "path": "@fixture", "name": "changed", "desc": None}, "reject"),
    (B, {"action": "unknown"}, "enum"),
    (B, {"action": "scan", "scan_root": "absent"}, "environment"),
    (J, {"job_id": "job_auto_docs_done"}, "result"),
    (J, {}, "missing"),
    (J, {"note": MARK}, "missing"),
    (J, {"job_id": None}, "reject"),
    (J, {"job_id": ""}, "required"),
    (J, {"job_id": 42}, "reject"),
    (J, {"job_id": "missing_detached_auto"}, "invalid"),
    (J, {"job_id": "없는값🌱"}, "invalid"),
    (S, {"session_context": CTX}, "seed"),
    (
        S,
        {"session_context": CTX, "client_gates": ["seed_ready_acceptance_guard"], "force": False},
        "seed",
    ),
    (S, {"session_context": {}}, "gaps"),
    (S, {}, "session"),
    (S, {"session_context": []}, "reject"),
    (S, {"session_context": CTX, "client_gates": [["x"]]}, "items"),
    (S, {"session_context": CTX, "force": "false"}, "reject"),
    (S, {"session_context": {**CTX, "goal": {"x": 1}}}, "observe"),
    (P, {}, "record"),
]


def offline(event, args):
    # Refuse network connections and external runtimes in the child.
    if event == "socket.connect" and isinstance(args[1], tuple):
        raise RuntimeError("Network disabled for the fixture")
    if event == "subprocess.Popen" and Path(args[0]).name != "git":
        raise RuntimeError("Only local Git topology queries are expected")


async def serve():
    sys.addaudithook(offline)
    from ouroboros.observability.logging import configure_logging

    configure_logging()
    import ouroboros
    from ouroboros.events.base import BaseEvent
    from ouroboros.mcp.server.adapter import create_ouroboros_server
    from ouroboros.persistence.brownfield import BrownfieldStore
    from ouroboros.persistence.event_store import EventStore

    assert Path(ouroboros.__file__).resolve().is_relative_to(Path(sys.argv[2]))
    url = "sqlite+aiosqlite:///fixture.db"
    store = EventStore(url)
    brown = BrownfieldStore(url)
    await store.initialize()
    await brown.initialize()
    for kind, data in [
        (
            "created",
            {"job_type": "auto", "status": "queued", "links": {"session_id": "auto_docs_done"}},
        ),
        (
            "completed",
            {"status": "completed", "result_text": "M1 public result", "is_error": False},
        ),
    ]:
        await store.append(
            BaseEvent(
                type="mcp.job." + kind,
                aggregate_type="job",
                aggregate_id="job_auto_docs_done",
                data=data,
            )
        )
    server = create_ouroboros_server(
        event_store=store, brownfield_store=brown, project_dir=Path.cwd(), durable_jobs=False
    )
    try:
        await server.serve()
    finally:
        await brown.close()
        await store.close()


SCHEMAS = {
    J: "981f4766dd5a596bbcaeeb01539625de2e6347783aa9aaf7c757e4aafc4db260",
    P: "37e5c38c4a552b9637e2dbbcfbf915b69f8d1355946162fd7da796dfb12e77f2",
    S: "f8ac6695fcafbf2065a2dfa0687d96d3fb62a3e654a645abb4aadd87bf35ce2f",
    B: "a90dca70ae3f756b35041dd1cb858259158d92a40100bcada17b939b56486654",
}
SCHEMA_ERRORS = {"reject": "type", "missing": "required", "enum": "enum", "items": "type"}
ERROR_TEXT = {
    "positive": "limit must be a positive integer",
    "integer_float": "limit must be a positive integer",
    "empty": "project_dir must be a non-empty path",
    "path": "'path' is required",
    "environment": "scan_root must be an existing directory",
    "required": "job_id is required",
    "session": "session_id is required",
    "items": "Invalid items for client_gates",
    "enum": "Invalid value for action",
    "reject": "type",
    "missing": "required",
}


def snapshot(project):
    with closing(sqlite3.connect(f"file:{project}/fixture.db?mode=ro", uri=True)) as db:
        dump = list(db.iterdump())
    files = {
        str(p.relative_to(project)): hashlib.sha256(p.read_bytes()).digest()
        for p in project.rglob("*")
        if p.is_file() and not p.name.startswith("fixture.db")
    }
    return dump, files


def check_response(expect, args, packet):
    if expect == "invalid":
        error = packet["error"]
        assert "result" not in packet and error["code"] == -32603
        job = args["job_id"]
        assert error["message"] == f"Job handle not found: {job}. Result unavailable."
        assert error["data"]["error_code"] == "job_handle_not_found"
        details = error["data"]["details"]
        assert details["job_id"] == job and details["lifecycle_status"] == "invalid"
        assert details["is_terminal"] is True and details["result_available"] is False
        assert details["reason"] == "not_found"
        return
    assert "error" not in packet
    result = packet["result"]
    meta = result.get("_meta", {})
    body = result["content"][0]["text"]
    assert result["isError"] is (expect in ERROR_TEXT), (expect, body[:100])
    if expect in ERROR_TEXT:
        assert ERROR_TEXT[expect] in body, body[:100]
        assert "structuredContent" not in result and "seed_id" not in meta and "repo" not in meta
    elif expect == "record":
        record = result["structuredContent"]
        assert record["workspace_path"] == args.get("workspace") and record["runs"] == []
        assert record["run_count"] == 0 and meta["read_only"] is True
    elif expect == "result":
        assert meta["job_id"] == args["job_id"] and meta["status"] == "completed"
        assert meta["is_terminal"] is True and body == "M1 public result"
    elif expect == "scan":
        assert meta["count"] == 0 and meta["repos"] == []
    elif expect == "register":
        assert meta["repo"]["name"] == "공개"
    elif expect == "gaps":
        assert meta["status"] == "gap_questions_required" and len(meta["gap_questions"]) == 2
        assert "seed_id" not in meta
    elif expect in ("seed", "observe"):
        goal = GOAL if expect == "seed" else "{'x': 1}"
        assert meta["status"] == "seed_generated" and f"Goal: {goal}" in body
    else:
        raise AssertionError(expect)


async def run(root, source, patched):
    project = root / "project"
    (project / "패키지").mkdir(parents=True)
    subprocess.run(
        ["git", "init", "-q"],
        cwd=project,
        env={"HOME": str(root), "GIT_CONFIG_NOSYSTEM": "1"},
        check=True,
    )
    params = StdioServerParameters(
        command="/bin/bash",
        args=[
            "-c",
            'set -o pipefail; tee ../in | env -i HOME="$PWD/.." PATH=/usr/bin:/bin GIT_CONFIG_NOSYSTEM=1 DO_NOT_TRACK=1 PYTHONPATH="$3" "$1" "$2" server "$3" 2>../err | tee ../out',
            "probe",
            sys.executable,
            str(HERE),
            str(source),
        ],
        cwd=project,
    )
    calls = []
    async with Client(params, read_timeout_seconds=20) as client:
        listing = await client.list_tools()
        schemas = {t.name.removeprefix("ouroboros_"): t.input_schema for t in listing.tools}
        for name, sha in SCHEMAS.items():
            assert (
                hashlib.sha256(json.dumps(schemas[name], sort_keys=True).encode()).hexdigest()
                == sha
            ), name
        print("tools", len(schemas), "pinned", len(SCHEMAS))
        state = snapshot(project)
        for name, fixture, expect in CASES:
            args = dict(fixture)
            if args.get("path") == "@fixture":
                args["path"] = str(project / "패키지")
            issue = next(Draft202012Validator(schemas[name]).iter_errors(args), None)
            assert (issue.validator if issue else None) == SCHEMA_ERRORS.get(expect), expect
            before = (root / "err").read_bytes().count(b"mcp.server.call_tool.start")
            try:
                answer = await client.call_tool("ouroboros_" + name, args)
                assert expect != "invalid" and answer.is_error is (expect in ERROR_TEXT), expect
            except MCPError as exc:
                assert (
                    expect == "invalid"
                    and exc.code == -32603
                    and exc.data["error_code"] == "job_handle_not_found"
                )
            next_state = snapshot(project)
            dispatch = (root / "err").read_bytes().count(b"mcp.server.call_tool.start") - before
            if patched:
                print(
                    len(calls) + 3,
                    name,
                    expect,
                    "dispatch",
                    dispatch,
                    "change",
                    state != next_state,
                )
            assert dispatch == int(expect not in SCHEMA_ERRORS)
            assert (state != next_state) == (expect == "register")
            state = next_state
            calls.append((name, args, expect))
    requests = [json.loads(line) for line in (root / "in").read_bytes().splitlines()]
    replies = [json.loads(line) for line in (root / "out").read_bytes().splitlines()]
    assert [q["method"] for q in requests] == ["server/discover", "tools/list"] + [
        "tools/call"
    ] * len(calls)
    ids = [q["id"] for q in requests]
    assert len(set(ids)) == len(ids) and [r["id"] for r in replies] == ids
    assert all(m["jsonrpc"] == "2.0" for m in requests + replies)
    for (name, args, expect), req, res in zip(calls, requests[2:], replies[2:], strict=True):
        assert req["params"]["arguments"] == args and req["params"]["name"] == "ouroboros_" + name
        check_response(expect, args, res)
    assert replies[2]["result"]["structuredContent"] == replies[-1]["result"]["structuredContent"]
    echoed = [r["id"] for r in replies if MARK in json.dumps(r)]
    stderr = (root / "err").read_bytes()
    logs = b"".join(p.read_bytes() for p in root.rglob("*.log") if p.is_file())
    trace = b"Traceback (most recent call last)"
    print(
        "pairs",
        len(ids),
        "stdout noise 0, tracebacks (wire, stderr, file)",
        [(root / "out").read_bytes().count(trace), stderr.count(trace), logs.count(trace)],
        "marker (stderr, file)",
        [stderr.count(MARK.encode()), logs.count(MARK.encode())],
        "wire marker ids",
        echoed,
    )
    assert (
        logs and trace not in stderr + (root / "out").read_bytes() and MARK.encode() not in stderr
    )
    if patched:
        assert not echoed and MARK.encode() not in logs
        for (_, _, expect), reply in zip(calls, replies[2:], strict=True):
            if expect in {"reject", "missing"}:
                assert (
                    reply["result"]["content"][0]["text"]
                    == f"Tool schema validation failed ({SCHEMA_ERRORS[expect]})"
                )
    else:
        assert echoed == [12, 15, 22] and MARK.encode() in logs
        assert "Failed validating" in replies[21]["result"]["content"][0]["text"]
    return logs.count(trace)


def compare():
    repo = HERE.parents[2]
    assert (
        hashlib.sha256((repo / "docs/api/mcp.md").read_bytes()).hexdigest()
        == "12d4595ae066c29424cca398b7ba34c6ef831c18af17b403f5b6736a12174a44"
    )
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        source = root / "src"
        # Use only the committed product tree, including on a shallow clone.
        tree = subprocess.check_output(["git", "rev-parse", "HEAD:src/ouroboros"], cwd=repo)
        assert tree.strip() == b"78aece6d9feaffdc1374216acfa242ed6774de79"
        archive = subprocess.check_output(["git", "archive", "HEAD", "src/ouroboros"], cwd=repo)
        with tarfile.open(fileobj=BytesIO(archive)) as bundle:
            bundle.extractall(root, filter="data")
        print("BASE")
        before = asyncio.run(run(root / "base", source, False))
        subprocess.run(["git", "apply", str(HERE.with_name("sdk.patch"))], cwd=root, check=True)
        print("PROPOSAL")
        after = asyncio.run(run(root / "proposal", source, True))
        assert before - after == sum(case[2] in {"reject", "missing"} for case in CASES)
        print("PASS: baseline echo reproduced and proposal verified")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without Python optimization")
    if sys.argv[1:2] == ["server"]:
        asyncio.run(serve())
    else:
        compare()
