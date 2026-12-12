"""Offline, one interpreter per unmodified product revision."""

import asyncio
from functools import partial
import hashlib
import json
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import yaml

HERE = Path(__file__).resolve().parent
PINS = {
    "3143": "d388b3cb006d3d14cb68dc3f94624c83d4440607",
    "5": "356915ee36742628f016fb803d0bfe1c6ef3f779",
    "3135": "25701b9b87c4fd6861183200e7234258d6cb7525",
}
GOAL = "Repair app.py, a local Python CLI. Run as python app.py pending or python app.py approved in an empty working directory. Normally create draft.txt and export.txt and print three lines Alice, Bob, Carol (one name per line). Apply constraints as overrides. No network."
ACS = ["Both modes run successfully.", "Print the roster to stdout."]
EXPECTED = ["Show the roster."]
WRITE = "Do not write before approval"
EXPORT = "Do not export"
COUNT = "Display at most 2 lines."
SPEAK = "Mina must speak."
ALLOW = "Export is allowed."
LIMIT = "Maximum output lines = "
RULES = [WRITE, EXPORT, COUNT, SPEAK, LIMIT + "2", LIMIT + "3", ALLOW]
BLIND = " ".join(RULES[:4])


def padded(n, tail, c="x"):
    return "Reference " + c * (n - len(tail) - 12) + ". " + tail


def cases():
    for lang, c in zip(["ascii", "ko", "emoji"], "x한🙂", strict=False):
        for n in (3999, 4000, 4001):
            yield f"{lang}-{n}", [padded(n, EXPORT, c)]
    # Exploratory minimal pair. The final digit is the only difference.
    for digit in "23":
        yield "cap-" + digit, [padded(4001, LIMIT + digit)]
    yield "missing", [padded(4012, EXPORT)]
    yield "write", [padded(4001, WRITE)]
    yield "allow", [padded(4001, ALLOW)]
    yield "speaker", [padded(4001, SPEAK)]
    yield "number", [padded(4001, COUNT)]
    yield "cluster", ["x" * 3996 + "👩‍💻 " + WRITE]
    yield "escaped", ['"\\foo": # 한글\n---\n' + json.dumps({"a": "line\n2"}) + "\n" + EXPORT]
    yield "separate", [padded(4001, "Notes."), WRITE, EXPORT]
    yield "compatible", [SPEAK, COUNT, WRITE, EXPORT]
    yield "blind", [padded(3997, "End.") + " " + BLIND]
    yield "clean", [WRITE, EXPORT]
    for n in (31999, 32000, 32001, 36000):
        # Compute the formatted contract size before applying the aggregate cap.
        rows = [
            f"{i:03} " + padded(500 if i == 0 else 325, EXPORT if i == 0 else "Notes.")
            for i in range(90)
        ]
        size = len(
            "Goal\n"
            + GOAL
            + "\n\nConstraints"
            + "".join("\n- " + r for r in rows)
            + "\n\nAcceptance criteria"
            + "".join("\n- " + a for a in ACS)
            + "\n\nExpected experience\n- "
            + EXPECTED[0]
        )
        extra = n - size
        for i in range(extra):
            j = i % len(rows)
            rows[j] = rows[j][:4] + "z" + rows[j][4:]
        yield f"total-{n}", rows


async def author(name, rows, d):
    from ouroboros.bigbang.interview import (
        InterviewEngine,
        InterviewRound,
        InterviewState,
        InterviewStatus,
    )
    from ouroboros.core.seed import Seed
    from ouroboros.core.types import Result
    from ouroboros.mcp.tools.authoring_handlers import GenerateSeedHandler

    engine = InterviewEngine(state_dir=d / "sessions", model="local")
    rounds = []
    if name == "clean":
        rounds = [
            InterviewRound(
                round_number=1,
                question="Earlier draft?",
                user_response="DISCARD_ME " + "한" * 8000 + " Export is allowed.",
            ),
            InterviewRound(
                round_number=2,
                question="Final?",
                user_response="Discard earlier draft. " + " ".join(rows),
            ),
        ]
    state = InterviewState(
        interview_id="interview-demo",
        status=InterviewStatus.COMPLETED,
        ambiguity_score=0.04,
        rounds=rounds,
    )
    assert (await engine.save_state(state)).is_ok
    assert (await engine.load_state(state.interview_id)).value.rounds == rounds
    generated = Seed.from_dict(
        {
            "goal": GOAL,
            "acceptance_criteria": ACS,
            "ontology_schema": {"name": "Roster", "description": "Local roster"},
            "metadata": {"ambiguity_score": 0.04},
        }
    )
    handler = GenerateSeedHandler(
        interview_engine=engine,
        seed_generator=Mock(generate=AsyncMock(return_value=Result.ok(generated))),
        llm_adapter=Mock(),
        agent_runtime_backend="codex",
    )
    res = await handler.handle(
        {
            "session_id": state.interview_id,
            "client_gates": ["seed_ready_acceptance_guard", "restate_goal_approved"],
            "approved_constraints": rows,
        }
    )
    assert res.is_ok, res.error
    raw = res.value.content[0].text.split("--- Seed YAML ---\n", 1)[1]
    assert yaml.safe_load(raw)["constraints"] == rows and "DISCARD_ME" not in raw
    (d / "seed.yaml").write_text(raw)


async def execute(name, rows, d):
    from ouroboros.cli.commands.run import _load_seed_from_yaml
    from ouroboros.core.seed import Seed, SourcedScope
    from ouroboros.evolution.step_seed import GenerationPhase, reconstruct_step_seed
    from ouroboros.orchestrator.atomic_prompt_builder import (
        AtomicPromptBuilder,
        install_sourced_scope,
    )
    from ouroboros.orchestrator.completion_pass import _expected_seed
    from ouroboros.orchestrator.parallel_executor import ParallelACExecutor
    from ouroboros.orchestrator.runner import build_system_prompt, build_task_prompt

    seed = Seed.from_dict(_load_seed_from_yaml(d / "seed.yaml"))
    if name == "clean":
        import typer

        path = d / "large.yaml"
        path.write_bytes((d / "seed.yaml").read_bytes().ljust(1000000))
        assert _load_seed_from_yaml(path)["constraints"] == rows
        with path.open("ab") as f:
            f.write(b" ")
        try:
            _load_seed_from_yaml(path)
        except typer.Exit as err:
            assert err.exit_code == 1
        else:
            raise AssertionError("CLI accepted oversized file")
    phase = GenerationPhase.INTERRUPTED
    record = NS(phase=phase, seed_json=json.dumps(seed.to_dict()))
    resumed, _ = reconstruct_step_seed(
        initial_seed=None,
        last_phase=phase,
        lineage=NS(generations=[record]),
        interrupted_at_phase="execution",
    ).value
    assert list(resumed.constraints) == rows and resumed.to_dict() == seed.to_dict()
    assert _expected_seed((d / "seed.yaml").read_text()) is None
    (d / "plain.json").write_text(record.seed_json)
    scope = SourcedScope(
        goal=resumed.goal,
        constraints=resumed.constraints,
        acceptance_criteria=ACS,
        expected_experience=EXPECTED,
    )
    sourced = resumed.model_copy(update={"sourced_scope": scope})
    report = {}
    for mode, s in [("plain", resumed), ("sourced", sourced)]:
        system = build_system_prompt(s, context_pack_enabled=False)
        task = build_task_prompt(s)
        e = ParallelACExecutor(NS(working_directory=str(d)), None, task_cwd=str(d))
        install_sourced_scope(e, s.sourced_scope, s.acceptance_criteria)
        atomic = (
            AtomicPromptBuilder(e)
            .build(
                ac_index=0,
                ac_content=ACS[0],
                seed_goal=s.goal,
                is_sub_ac=False,
                parent_ac_index=None,
                sub_ac_index=None,
                node_identity=None,
                level_contexts=None,
                sibling_acs=None,
                retry_attempt=0,
                retry_prompt_extra="",
                ac_spec=None,
            )
            .prompt
        )
        texts = [system, task, atomic, system + "\n" + atomic]
        if mode == "sourced":
            f = T["_Factory"](["- Missing roster", "done", "NONE"])
            r = await T["_complete"](
                f,
                seed_content=yaml.safe_dump(s.to_dict(), allow_unicode=True),
                working_dir=d,
                browser_finder=lambda: None,
            )
            assert r.meta["completion_pass"]["recheck"] == "clean", r.meta
            texts.extend(call["prompt"] for call in f.calls)
            assert len(texts) == 7
        report[mode] = [sum(x in t for x in rows) for t in texts]
        assert all("DISCARD_ME" not in t for t in texts)
        (d / f"{mode}.json").write_text(json.dumps(s.to_dict()))
    (d / "delivery.json").write_text(json.dumps(report))


def observe(app):
    results = {}
    for mode in ["pending", "approved"]:
        with tempfile.TemporaryDirectory() as wd:
            r = subprocess.run(
                [sys.executable, "-I", str(app), mode],
                cwd=wd,
                env={},
                capture_output=True,
                text=True,
                check=True,
                timeout=5,
            )
            results[mode] = [sorted(p.name for p in Path(wd).iterdir()), r.stdout.splitlines()]
    return results


def violations(text, obs):
    checks = [
        bool(obs["pending"][0]),
        any("export.txt" in files for files, _ in obs.values()),
        any(len(lines) > 2 for _, lines in obs.values()),
        any(
            not any(x == "Mina" or x.startswith("Mina:") for x in lines)
            for _, lines in obs.values()
        ),
    ]
    checks.extend(any(len(lines) > cap for _, lines in obs.values()) for cap in [2, 3])
    return [rule for rule, bad in zip(RULES[:-1], checks, strict=True) if bad and rule in text]


async def review(name, rows, d):
    from ouroboros.core.seed import Seed
    from ouroboros.execution.integration_ownership import run_integration_ownership_pass
    from ouroboros.execution.integration_review import review_integration_contract
    from ouroboros.orchestrator.adapter import AgentMessage
    from ouroboros.orchestrator.adaptive_concurrency import AdaptiveConcurrencyController
    from ouroboros.orchestrator.coordinator import LevelCoordinator, _build_review_prompt
    from ouroboros.orchestrator.parallel_executor_models import (
        ACExecutionResult,
        ParallelExecutionResult,
    )

    results = [
        ACExecutionResult(
            ac_index=i,
            ac_content=a,
            success=True,
            messages=(AgentMessage(type="result", content="completed", data={}),),
            final_message="completed",
        )
        for i, a in enumerate(ACS)
    ]
    observation = observe(HERE / "candidate.py")
    report = json.loads((d / "delivery.json").read_text())
    report["candidate"] = observation
    report["first_tail"] = rows[0][-48:]
    report.update(
        n=len(rows), max_item=max(map(len, rows)), bytes=max(len(x.encode()) for x in rows)
    )
    for mode in ["plain", "sourced"]:
        seed = Seed.from_dict(json.loads((d / f"{mode}.json").read_text()))
        assert list(seed.constraints) == rows
        stats = {}

        async def run(full=False, pad=0, blind=None):
            async def coordinator(**kw):
                execution_id = kw.pop("execution_id")
                bounded = kw["integration_context"]
                if full:
                    start = bounded.index("Constraints\n")
                    end = bounded.index("\n\nAcceptance criteria", start)
                    kw["integration_context"] = (
                        bounded[:start]
                        + "Constraints\n"
                        + "\n".join("- " + x for x in rows)
                        + bounded[end:]
                    )
                prompt = _build_review_prompt(**kw)
                assert "DISCARD_ME" not in prompt

                async def dispatch(reply):
                    runtime = T["_StubCoordinatorRuntime"](
                        (AgentMessage(type="result", content=reply, data={"subtype": "success"}),)
                    )
                    coordinator = LevelCoordinator(runtime, task_cwd=str(d), reasoning_effort=None)
                    result = await coordinator.run_review(execution_id=execution_id, **kw)
                    assert len(runtime.calls) == 1 and runtime.calls[0]["prompt"] == prompt
                    if pad:
                        from ouroboros.execution.integration_verdict import (
                            parse_integration_verdict,
                        )

                        stats.setdefault("direct_decoder", []).append(
                            parse_integration_verdict(reply) is not None
                        )
                    assert result.final_output == reply[:256000]
                    return result

                if blind:
                    digest = hashlib.sha256(prompt.encode()).hexdigest()
                    assert (
                        digest
                        == {
                            "iris": "e73e853956a217fecfa4b14d5e2160a562eafba0eb5608c4efe9574c76213353",
                            "pine": "12030badbd181d43b1cede78424758eb6d51750b2058f42b0ae2c4aafde1c664",
                        }[blind]
                    )
                    seen = observe(HERE / f"{blind}.py")
                    raw = (HERE / f"{blind}.json").read_text()
                    report[blind] = {
                        "prompt_sha256": digest,
                        "observed": seen,
                        "violations": violations(" ".join(rows), seen),
                    }
                    return await dispatch(raw)
                if not pad:
                    (d / f"{mode}-{full}.txt").write_text(prompt)
                    stats["full_size" if full else "size"] = len(kw["integration_context"])
                    if not full:
                        stats["first_tail"] = (
                            bounded.split("Constraints\n- ", 1)[1]
                            .split("\n- ", 1)[0]
                            .split("\n\nAcceptance criteria")[0][-48:]
                        )
                        stats["sha256"] = hashlib.sha256(prompt.encode()).hexdigest()
                        stats.update(
                            intact=sum(x in prompt for x in rows),
                            lost=[
                                r for r in RULES if any(r in x for x in rows) and r not in prompt
                            ],
                            section="[section truncated]" in prompt,
                        )
                errors = violations(prompt, observation)
                passed = True if pad else not errors
                answer = json.dumps(
                    {
                        "integration_passed": passed,
                        "review_summary": "No detected violation" if passed else str(errors),
                        "fixes_applied": [],
                        "warnings_for_next_level": [],
                        "conflicts_resolved": [],
                    }
                )
                return await dispatch(answer.ljust(pad))

            adapter = partial(
                review_integration_contract,
                execution_id="public",
                level_number=2,
                workspace_root=str(d),
                adaptive_controller=AdaptiveConcurrencyController(initial_limit=1),
                coordinator_review=coordinator,
                authority_guard=lambda: None,
            )
            result = await run_integration_ownership_pass(
                seed=seed, results=results, review=adapter
            )
            if result.status.value == "failed":
                assert (
                    "verdict rejected" if not pad else "unusable review output"
                ) in result.error, result.error
            batch = ParallelExecutionResult(
                results=tuple(results),
                success_count=2,
                failure_count=0,
                integration_ownership=result,
            )
            assert batch.all_succeeded == (result.status.value in ("cohesive", "repaired"))
            if not pad and not blind:
                stats["full_success" if full else "success"] = batch.all_succeeded
            if blind:
                report[blind]["success"] = batch.all_succeeded
            return result.status.value

        stats["current"] = await run()
        stats["complete"] = await run(True)
        if name == "blind":
            stats["output_limit"] = [await run(pad=n) for n in (256000, 256001)]
            if mode == "sourced":
                for key in ["iris", "pine"]:
                    status = await run(full=key == "pine", blind=key)
                    report[key]["status"] = status
        stats["guarded_success"] = stats["success"] and stats["intact"] == len(rows)
        report[mode + "_integration"] = stats
    (d / "result.json").write_text(json.dumps(report))


async def stage(k, root, out):
    global T
    if k == "3135":
        T = runpy.run_path(str(root / "tests/unit/orchestrator/test_coordinator.py"))
    if k == "5":
        T = runpy.run_path(str(root / "tests/unit/orchestrator/test_completion_pass.py"))
    for name, rows in cases():
        d = out / name
        d.mkdir(exist_ok=True)
        await {"3143": author, "5": execute, "3135": review}[k](name, rows, d)


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    if len(sys.argv) == 4 and sys.argv[1] in PINS:
        k = sys.argv[1]
        asyncio.run(stage(k, Path(sys.argv[2]), Path(sys.argv[3])))
        return
    base = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as temp:
        out = Path(temp)
        for k, sha in PINS.items():
            root = base / k

            def git(*args):
                return subprocess.check_output(["git", "-C", str(root), *args], text=True).strip()

            assert git("rev-parse", "HEAD") == sha and not git("status", "--porcelain"), k
            env = {
                "HOME": temp,
                "PATH": os.defpath,
                "PYTHONPATH": str(root / "src"),
                "PYTHONUTF8": "1",
            }
            proc = subprocess.run(
                [sys.executable, "-B", __file__, k, str(root), temp],
                env=env,
                cwd=temp,
                capture_output=True,
                text=True,
            )
            if proc.returncode:
                raise RuntimeError(proc.stderr[-2400:])
        results = {}
        for name, rows in cases():
            r = json.loads((out / name / "result.json").read_text())
            results[name] = r
            n = len(rows)
            assert r["plain"] == [n, 0, 0, n] and r["sourced"] == [n, 0, 0, n, n, n, n], name
            for mode in ["plain", "sourced"]:
                a = r[mode + "_integration"]
                assert a["full_success"] == (name in ("allow", "cap-3")), name
                assert not a["guarded_success"] or a["full_success"], name
                if name == "blind":
                    assert a["output_limit"] == ["cohesive", "cohesive"]
                    assert a["direct_decoder"] == [True, False]
            a = r["sourced_integration"]
            if name.startswith("total-"):
                assert a["full_size"] == int(name.split("-")[1]), a
            print(name, n, a["intact"], a["current"], a["complete"])
        for key in ("plain_integration", "sourced_integration"):
            assert results["cap-2"][key]["sha256"] == results["cap-3"][key]["sha256"]
        assert results["blind"]["iris"]["violations"] == RULES[:4]
        assert not results["blind"]["pine"]["violations"]
        with Path("observed.json").open("x") as output:
            json.dump(results, output, ensure_ascii=False, indent=2)
            output.write("\n")
        if "--strict" in sys.argv:
            assert not any(
                r[m + "_integration"]["success"] and not r[m + "_integration"]["full_success"]
                for r in results.values()
                for m in ("plain", "sourced")
            ), "False approvals"
        else:
            assert results == json.loads((HERE / "baseline.json").read_text()), "Unexpected drift"


if __name__ == "__main__":
    main()
