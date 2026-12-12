"""Offline characterization of public MCP integer inputs at T1. Run without -O."""

import asyncio
import os
import sys
import json
import tempfile
import sqlite3
from contextlib import closing
from pathlib import Path

script = Path(__file__).resolve()


def guard(event, args):
    if event in (
        "socket.connect",
        "socket.sendto",
        "socket.getaddrinfo",
        "os.system",
        "os.exec",
        "os.posix_spawn",
    ) or (event == "subprocess.Popen" and (len(sys.argv) > 1 or args[0] != sys.executable)):
        with open("blocked", "a") as f:
            print(event, file=f)
        raise RuntimeError("offline")


async def serve():
    from ouroboros.observability.logging import configure_logging

    configure_logging()
    from ouroboros.mcp.server.adapter import create_ouroboros_server
    from ouroboros.persistence.brownfield import BrownfieldStore
    from ouroboros.persistence.event_store import EventStore

    url = "sqlite+aiosqlite:///fixture.db"
    events, brown = EventStore(url), BrownfieldStore(url)
    await events.initialize()
    await brown.initialize()
    server = create_ouroboros_server(
        event_store=events, brownfield_store=brown, project_dir=Path.cwd(), durable_jobs=False
    )
    from ouroboros.events.base import BaseEvent
    from ouroboros.mcp.tools import (
        auto_handler as auto,
        execution_handlers as ex,
        ralph_handlers as r,
    )

    def note(**data):
        with open("trace", "a") as f:
            print(json.dumps(data, allow_nan=False), file=f)

    async def add(kind, agg, key, **data):
        await events.append(BaseEvent(type=kind, aggregate_type=agg, aggregate_id=key, data=data))

    await add(
        "orchestrator.session.started",
        "session",
        "sess",
        execution_id="exec",
        seed_id="seed",
        start_time="2026-04-05T12:00:00+00:00",
    )
    await add(
        "workflow.progress.updated",
        "execution",
        "exec",
        execution_id="exec",
        total_count=3,
        acceptance_criteria=[
            dict(index=i, content=f"node{i}", status="pending") for i in range(1, 4)
        ],
    )
    for key in ["L"] + [f"L{i}" for i in range(20)]:
        await add("lineage.created", "lineage", key, goal="fixture")
        for i in range(1, 4):
            await add(
                "lineage.generation.started",
                "lineage",
                key,
                generation_number=i,
                seed_id=f"seed{i}",
            )
    for kind in ("tool.call.started", "tool.call.returned"):
        await add(
            kind, "execution", "cap", call_id="fixture", tool_name="Synthetic", is_error=False
        )
    await add(
        "lineage.generation.completed",
        "lineage",
        "L",
        generation_number=3,
        seed_id="seed3",
        ontology_snapshot=dict(name="fixture", description="fixture", fields=[]),
        evaluation_summary=dict(
            final_approved=True,
            highest_stage_passed=1,
            ac_results=[
                dict(ac_index=i, ac_content=f"criterion{i + 1}", passed=True) for i in range(3)
            ],
        ),
    )
    import importlib

    hud = importlib.import_module("ouroboros.mcp.tools.ac_tree_hud_handler")
    read = hud.read_runtime_history

    async def history(*a, **kw):
        if "after_cursor" in kw:
            note(cursor=kw["after_cursor"])
        return await read(*a, **kw)

    hud.read_runtime_history = history

    def stop(state, *a, **kw):
        note(rounds=state.max_interview_rounds, repair=state.max_repair_rounds)
        raise ValueError("fixture stop")

    auto.ensure_auto_worktree = stop
    auto.AutoStore.save = lambda self, state: stop(state)

    async def terminal(*a, **kw):
        note(terminal=True)
        raise ValueError("fixture terminal")

    for mod in (ex, r):
        mod.should_dispatch_via_plugin = lambda *a, **kw: True
        mod.dispatch_plugin_terminal = terminal
        mod.start_background_tool_job = terminal

    def observe(builder):
        def wrapped(**kwargs):
            result = builder(**kwargs)
            note(
                **{
                    k: v
                    for k, v in kwargs.items()
                    if k
                    in (
                        "max_iterations",
                        "max_generations",
                        "oscillation_window",
                        "grade_regression_window",
                    )
                }
            )
            return result

        return wrapped

    ex.build_execute_subagent = observe(ex.build_execute_subagent)
    r.build_ralph_subagent = observe(r.build_ralph_subagent)
    handlers = server._tool_handlers
    from types import SimpleNamespace as NS
    from ouroboros.bigbang.interview import InterviewEngine, InterviewState
    from ouroboros.mcp.tools.authoring_handlers import InterviewHandler
    from ouroboros.core.types import Result
    from ouroboros.interview_adapters.inline_materials import InlineMaterial, MaterialDraft
    from ouroboros.interview_adapters.material_evidence import revision, confirmation_prompt
    from ouroboros.evolution.projector import LineageProjector

    async def complete(*a, **kw):
        return Result.ok(NS(content=answer))

    adapter = NS(complete=complete)
    engine = InterviewEngine(llm_adapter=adapter, state_dir=Path.cwd(), model="synthetic")
    interview = InterviewHandler(interview_engine=engine, llm_adapter=adapter, data_dir=Path.cwd())
    interview._create_interview_engine = lambda: (engine, adapter)
    server.register_tool(interview)
    cases = {}

    def question(text, multi):
        return dict(
            question=text,
            choices=["Gardeners", "Doctors", "Teachers", "Drivers"],
            direct_input_label="Type another answer",
            multi_select=multi,
        )

    for key in ("selected_first_choice", "selected_first_choices", "batch_page_size"):
        multi = key.endswith("choices")
        args = dict(initial_context="Build a tool")
        if key == "batch_page_size":
            args.update(structured_first_batch=True)
            answer = json.dumps(
                dict(
                    questions=[
                        dict(
                            presentation=question(q, False),
                            dimension=dim,
                            recommended_index=1,
                            depends_on=[],
                        )
                        for q, dim in zip(
                            ["Who uses it?", "Who funds it?", "Who tests it?"],
                            ["goal", "constraint", "success"],
                        )
                    ]
                )
            )
        else:
            args.update(structured_first_question=True, multi_select_first_question=multi)
            answer = json.dumps(
                question("Who uses it? Select all that apply." if multi else "Who uses it?", multi)
            )
        # Single-question IDs use seconds, so keep fixture starts distinct.
        await asyncio.sleep(1.05)
        start = await interview.handle(args)
        assert start.is_ok, start.error
        template = (await engine.load_state(start.value.meta["session_id"])).value
        for i in range(21):
            sid = f"{key}_{i}"
            if key == "batch_page_size":
                cases[sid] = dict(session_id=template.interview_id)
                continue
            state = InterviewState.model_validate(
                {**template.model_dump(), "interview_id": sid, "persistence_revision": ""}
            )
            assert (await engine.save_state(state)).is_ok
            cases[sid] = dict(session_id=sid)
    answer = "What should it do?"
    source = InlineMaterial(
        text="one two three four five",
        status="ready",
        draft=MaterialDraft(
            source_quotes=tuple("one two three four five".split()), inferred_assumptions=()
        ),
    )
    for i, v in enumerate([2, 2, 1, 0, -1, 1, 1, 1, 1, 0, -1, 1, 3, 3, 4, 4, 5, 5]):
        sid = f"material_evidence_index_{i}"
        assert (
            await engine.save_state(InterviewState(interview_id=sid, inline_material=source))
        ).is_ok
        cases[sid] = dict(
            session_id=sid,
            material_evidence_revision=revision(source),
            material_evidence_response="INCLUDE",
            material_evidence_prompt=confirmation_prompt(
                source, "source_quote", v if 0 <= v < 5 else 0, "include", session_id=sid
            ),
        )
    Path("cases").write_text(json.dumps(cases))
    for i in range(3):
        await brown.register(f"/fixture/repo{i}", f"repo{i}")

    def wrap(fn):
        async def handle(self, arguments, *a, **kw):
            note(args=arguments)
            result = await fn(self, arguments, *a, **kw)
            if self is interview:
                state = (await engine.load_state(arguments["session_id"])).value
                if state.inline_material:
                    note(decisions=[x.index for x in state.inline_material.evidence_decisions])
                elif "batch_page_size" in arguments:
                    note(
                        pages=[]
                        if result.is_err
                        else list(map(len, result.value.meta["question_pages"]))
                    )
                else:
                    note(saved=state.rounds[0].user_response if state.rounds else None)
            if "to_generation" in arguments:
                history = await events.replay_lineage(arguments["lineage_id"])
                note(
                    replayed=LineageProjector().project(history).current_generation,
                    writes=[
                        x.data["to_generation"] for x in history if x.type == "lineage.rewound"
                    ],
                )
            return result

        return handle

    for cls in {type(h) for h in handlers.values()}:
        if "handle" in vars(cls):
            cls.handle = wrap(cls.handle)
    manager = handlers["ouroboros_job_wait"]._job_manager
    original = type(manager).wait_for_change

    async def wait(self, *a, **kw):
        note(wait=kw)
        return await original(self, *a, **kw)

    type(manager).wait_for_change = wait

    async def mailbox(self, signal):
        note(version=signal.expected_contract_version)
        raise ValueError("fixture mailbox")

    type(handlers["ouroboros_session_signal"].mailbox).request = mailbox
    try:
        await server.serve()
    finally:
        await brown.close()
        await events.close()


def check(name, k, v, error, trace, msg):
    """Characterization expectations independent of the server's validators."""
    if isinstance(v, list):
        if len(v) > 4:
            assert error and not trace
            return "wire-reject"
        assert not error and trace == [
            dict(
                saved="[from-user] Selected options (JSON): "
                + json.dumps(["Gardeners", "Doctors", "Teachers", "Drivers"] if v else [])
            )
        ]
        return f"saved-count-{len(v)}"
    n = name.removeprefix("start_")
    integer = type(v) is int
    if type(v) not in (int, float) or int(v) != v:
        assert error and not trace and ("schema validation failed" in msg or "Invalid items" in msg)
        return "wire-reject"
    i = int(v)

    def reject(fragment):
        assert error and fragment in msg and not trace, (name, k, v, msg, trace)
        return "reject"

    if n == "auto":
        if k == "max_interview_rounds" and (not integer or i < 1):
            return reject(k)
        assert (
            error
            and "fixture stop" in msg
            and trace == [dict(rounds=i if k == "max_interview_rounds" else 50, repair=5)]
        )
        return "state-" + str(trace[0]["rounds"]) if k == "max_interview_rounds" else "ignored"
    if n in ("ralph", "execute_seed"):
        if n == "ralph" and not (1 if k == "max_generations" else 2) <= i <= 10:
            return reject(k)
        assert error and "fixture terminal" in msg and trace[1:] == [dict(terminal=True)]
        actual = trace[0][k]
        assert type(actual) is (int if n == "ralph" else type(v)) and actual == v
        return f"builder-{actual}"
    if n == "session_signal":
        if not integer or i < 1:
            return reject(k)
        assert error and "fixture mailbox" in msg and trace == [dict(version=i)]
        return f"mailbox-{i}"
    if n == "job_wait":
        if i < 0:
            return reject(k)
        expected = dict(cursor=0, timeout_seconds=0)
        expected[k] = min(i, 5) if k == "timeout_seconds" else i
        assert error and "Job not found" in msg and trace == [dict(wait=expected)]
        return f"wait-{expected[k]}"
    if n == "query_projection":
        if not integer or i < 1:
            return reject(k)
        if i == 1:
            return reject("exceeds limit 1")
        assert not error and "Events inspected: 2" in msg, msg
        return "project-2"
    if n == "query_events":
        if k == "offset" and not integer:
            return reject("cannot be interpreted as an integer")
        count = 50 if k == "offset" else (89 if i < 0 else i)
        assert not error and f"found {count} events" in msg
        if k == "offset":
            assert f"Showing {i} to" in msg
        import re

        with closing(sqlite3.connect("file:fixture.db?mode=ro", uri=True)) as db:
            ids = [
                row[0]
                for row in db.execute("SELECT id FROM events ORDER BY timestamp DESC,id DESC")
            ]
        start = max(i, 0) if k == "offset" else 0
        assert re.findall(r"^   ID: (.+)$", msg, re.M) == ids[start : start + count]
        return f"rows-{count}"
    if n == "brownfield":
        rows = list(range(3))
        rows = rows[max(0, i) :] if k == "offset" else rows[: i if i >= 0 else None]
        assert not error and rows == [j for j in range(3) if f"repo{j}:" in msg]
        return "repos-" + "".join(map(str, rows))
    if n == "interview":
        if k == "batch_page_size":
            ok = integer and 1 <= i <= 5
            pages = [min(i, 3 - j) for j in range(0, 3, i)] if ok else []
            assert trace == [dict(pages=pages)]
            result = "pages-" + "".join(map(str, pages))
        elif k == "material_evidence_index":
            ok = integer and 0 <= i < 5
            assert trace == [dict(decisions=[i] if ok else [])]
            result = f"include-{i}"
        else:
            ok = integer and 1 <= i <= 4
            saved = None
            if ok:
                choice = ["Gardeners", "Doctors", "Teachers", "Drivers"][i - 1]
                saved = "[from-user] " + (
                    "Selected options (JSON): " + json.dumps([choice])
                    if k.endswith("choices")
                    else choice
                )
            assert trace == [dict(saved=saved)]
            result = f"saved-{i}"
        assert error != ok, (k, v, msg)
        return result if ok else "reject"
    if n == "evolve_rewind":
        ok = 1 <= i < 3
        assert error != ok and json.dumps(trace) == json.dumps(
            [dict(replayed=i if ok else 3, writes=[v] if ok else [])]
        )
        if ok:
            assert f"/gen_{v}" in msg
        return f"event-{v}" if ok else "reject"
    if n == "ac_dashboard":
        assert not error and f"AC {i} History" in msg
        assert [j for j in range(1, 4) if f"criterion{j}" in msg] == ([i] if 1 <= i <= 3 else []), (
            msg
        )
        return f"criterion-{i}" if 1 <= i <= 3 else "no-data"
    assert n == "ac_tree_hud" and not error
    cursor = max(0, i) if k == "cursor" and integer else 0
    nodes = 0 if cursor == 2 else max(1, i) if k == "max_nodes" and integer else 3
    assert trace == [dict(cursor=cursor)] and ("No AC tree change" in msg) == (cursor == 2)
    assert [j for j in range(1, 4) if f"node{j}" in msg] == list(range(1, nodes + 1))
    return f"cursor-{cursor}/nodes-{nodes}"


def dump():
    with closing(sqlite3.connect("file:fixture.db?mode=ro", uri=True)) as db:
        return list(db.iterdump())


async def run():
    from mcp.client import Client
    from mcp.client.stdio import StdioServerParameters
    from jsonschema import Draft202012Validator

    params = StdioServerParameters(
        command=sys.executable, args=[str(script), "child"], env=dict(os.environ), cwd=Path.cwd()
    )
    async with Client(params, read_timeout_seconds=30) as client:
        tools = (await client.list_tools()).tools
        assert len(tools) == 37
        seen = set()
        print("tool\tfield\tvalue\tschema\thandler\toutcome")
        for t in tools:
            s = t.input_schema
            name = t.name.removeprefix("ouroboros_")

            for k, p in s["properties"].items():
                array = p.get("items", {}).get("type") == "integer"
                if not array and p.get("type") != "integer":
                    continue
                if (name, k) == ("project_status", "limit"):
                    continue
                seen.add((name, k))
                base = {key: "fixture" for key in s["required"]}
                base.update(
                    dict(
                        auto=dict(goal="fixture"),
                        execute_seed=dict(seed_content="goal: fixture"),
                        session_signal=dict(mode="inform", source="user"),
                        query_projection=dict(execution_id="cap"),
                        brownfield=dict(action="query"),
                        ac_dashboard=dict(mode="ac", lineage_id="L"),
                        ac_tree_hud=dict(session_id="sess", view="tree"),
                        interview=dict(session_id="fixture"),
                    ).get(name.removeprefix("start_"), {})
                )
                if k == "material_evidence_index":
                    base.update(
                        material_evidence_action="include", material_evidence_kind="source_quote"
                    )
                vals = [2, 2.0, 1.5, 0, -1, True, "2", 1, 1.0, 0.0, -1.0, False]
                if "ralph" in name:
                    vals += [10, 10.0, 11, 11.0]
                if k in ("batch_page_size", "timeout_seconds"):
                    vals += [5, 5.0, 6, 6.0]
                if k in (
                    "to_generation",
                    "ac_index",
                    "material_evidence_index",
                    "selected_first_choice",
                    "selected_first_choices",
                ):
                    vals += [3, 3.0, 4, 4.0]
                if k == "material_evidence_index":
                    vals += [5, 5.0]
                if k in ("selected_first_choice", "selected_first_choices"):
                    vals += [5, 5.0]
                if array:
                    vals += [[], [1, 2, 3, 4], [1, 2, 3, 4, 5]]
                for i, v in enumerate(vals):
                    if name == "interview":
                        base.update(json.loads(Path("cases").read_text())[f"{k}_{i}"])
                    if k == "to_generation":
                        base["lineage_id"] = f"L{i}"
                    args = {**base, k: [v] if array and not isinstance(v, list) else v}
                    valid = type(v) == int or type(v) == float and v.is_integer()
                    if isinstance(v, list):
                        valid = len(v) <= 4
                    json.dumps(args, allow_nan=False)
                    before = dump()
                    assert Draft202012Validator(s).is_valid(args) == valid, (name, k, v)
                    Path("trace").write_text("")
                    from mcp.shared.exceptions import MCPError

                    try:
                        res = await client.call_tool(t.name, args)
                    except MCPError as exc:
                        from types import SimpleNamespace as NS

                        res = NS(is_error=True, content=[NS(text=str(exc))])
                    trace = [json.loads(l) for l in Path("trace").read_text().splitlines()]
                    msg = res.content[0].text if res.content else ""
                    assert bool(trace) == valid, (name, k, v, msg)
                    if valid:
                        assert json.dumps(trace[0]["args"][k]) == json.dumps(args[k])
                    else:
                        assert res.is_error
                    if k != "to_generation" or res.is_error:
                        assert dump() == before, (name, k, v)
                    outcome = check(name, k, v, res.is_error, trace[1:], msg)
                    print(
                        t.name,
                        k,
                        json.dumps(args[k], allow_nan=False),
                        int(valid),
                        int(bool(trace)),
                        outcome,
                        sep="\t",
                        flush=True,
                    )
        fields = {
            "auto": "max_interview_rounds max_repair_rounds",
            "execute_seed": "max_iterations",
            "ralph": "max_generations oscillation_window grade_regression_window",
            "job_wait": "cursor timeout_seconds",
            "session_signal": "expected_contract_version",
            "query_projection": "limit",
            "query_events": "limit offset",
            "brownfield": "limit offset",
            "interview": "batch_page_size selected_first_choice selected_first_choices material_evidence_index",
            "ac_tree_hud": "cursor max_nodes",
            "ac_dashboard": "ac_index",
            "evolve_rewind": "to_generation",
        }
        for key in ("auto", "execute_seed", "ralph"):
            fields["start_" + key] = fields[key]
        assert seen == {(tool, key) for tool, keys in fields.items() for key in keys.split()}
        assert len(seen) == 28


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    if len(sys.argv) > 1 and (
        sys.argv[1:] != ["child"]
        or not Path("t2-sandbox").exists()
        or os.environ.get("HOME") != str(Path.cwd())
    ):
        raise SystemExit("Run probe.py without arguments")
    with tempfile.TemporaryDirectory() as d:
        if len(sys.argv) == 1:
            os.chdir(d)
            Path("t2-sandbox").touch()
            os.environ.clear()
            os.environ.update(
                HOME=d,
                PATH=d,
                DO_NOT_TRACK="1",
                PYTHONPATH=str(script.parents[1] / "src"),
                PYTHONDONTWRITEBYTECODE="1",
            )
            for cli in ["claude", "codex", "ooo", "copilot"]:
                Path(cli).write_text("#!/bin/sh\necho CLI >>blocked\nexit 126\n")
                Path(cli).chmod(0o700)
        sys.addaudithook(guard)
        asyncio.run(run() if len(sys.argv) == 1 else serve())
        assert not Path("blocked").exists()
