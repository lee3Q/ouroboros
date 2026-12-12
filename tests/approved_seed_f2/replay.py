"""Reuse the pinned worker verbatim. Never project or patch an F2 Seed after generation."""

import asyncio
import hashlib
import json
from pathlib import Path
import sys
from unittest.mock import AsyncMock, Mock

import yaml

sys.path.insert(0, str(Path.cwd()))
import flow  # pinned P2 reads pin and output folder from argv

from ouroboros.core.seed import Seed

root = flow.root
pin = flow.pin
cases = flow.f["cases"] + [
    [
        "fresh",
        "simulated",
        ["Add plume=amber.", "Withdraw plume.", "Use trim=indigo."],
        ["Use trim=indigo."],
        {"trim": "indigo"},
    ]
]


def entry(key, kind, text, decision="approve"):
    return {
        "source_id": key if decision == "archive" else "host." + key,
        "slot": key,
        "kind": kind,
        "text": text,
        "decision": decision,
    }


async def generate(name, goal, ac, old, active, hold=False):
    from ouroboros.bigbang.interview import InterviewRound, InterviewState, InterviewStatus
    from ouroboros.mcp.tools.approval_manifest import digest
    from ouroboros.mcp.tools.authoring_handlers import GenerateSeedHandler

    state = InterviewState(
        interview_id=name,
        status=InterviewStatus.COMPLETED,
        ambiguity_score=0.04,
        initial_context=goal,
        rounds=[
            InterviewRound(round_number=i, question="Review?", user_response=line)
            for i, line in enumerate(old, 1)
        ],
    )
    path = root / f"interview_{name}.json"
    snapshot = state.model_dump_json()
    path.write_text(snapshot)
    entries = [entry("initial", "history", goal, "archive"), entry("goal", "goal", goal)]
    entries.extend(entry(f"ac{i}", "criterion", x) for i, x in enumerate(ac))
    entries.extend(entry(f"round.{i + 1}", "history", x, "archive") for i, x in enumerate(old))
    entries.extend(entry(f"rule{i}", "constraint", x) for i, x in enumerate(active or []))
    if name not in ("export", "conflict"):
        entries.append(entry("view", "experience", "Readable badge."))
    if name == "conflict":
        for i in [12, 13]:
            unresolved = entry(f"raw{i}", "constraint", old[i], "pending")
            unresolved["slot"] = "compression"
            entries.append(unresolved)
    elif name == "unclear":
        entries.append(entry("partial", "constraint", old[1], "pending"))
    sheet = {
        "version": "v1",
        "approved_constraint_count": len(active or []),
        "snapshot": digest(state),
        "entries": entries,
        "human_decision": "pending" if name == "unsigned" else "approve_complete",
    }
    (root / f"{name}-review.json").write_text(flow.dump(sheet))
    hostile = Mock(generate=AsyncMock(side_effect=AssertionError("retired generator path")))
    handler = GenerateSeedHandler(
        data_dir=root, seed_generator=hostile, agent_runtime_backend="codex"
    )
    result = await handler.handle(
        {
            "session_id": name,
            "client_gates": ["seed_ready_acceptance_guard", "restate_goal_approved"],
            "approval_manifest": sheet,
        }
    )
    hostile.generate.assert_not_awaited()
    assert path.read_text() == snapshot
    if hold:
        assert result.is_err and result.error.error_code == "approval_required"
        return
    assert result.is_ok, result.error
    doc = yaml.safe_load(result.value.content[0].text.split("--- Seed YAML ---\n")[1])
    seed = Seed.from_dict(doc)
    assert seed.goal == goal and [x.description for x in seed.acceptance_criteria] == ac, (
        seed.goal,
        seed.acceptance_criteria,
        ac,
    )
    assert seed.constraints == seed.sourced_scope.constraints == tuple(active)
    assert not seed.requester_answers and not seed.sourced_scope.assumptions
    (root / f"{name}.yaml").write_text(flow.wire(seed))


async def main():
    if pin == "current":
        d = json.loads((root / "fixture.json").read_text())
        for hold in [True, False]:
            await generate(
                "conflict" if hold else "export",
                d["goal"],
                d["acceptance_criteria"],
                list(d["before"].values()) + list(d["requests"].values()),
                d["expected_after_example_vote"][:-1] if hold else d["expected_after_example_vote"],
                hold,
            )
    if pin == "3135":
        exported = yaml.safe_load((root / "export.yaml").read_text())
        prompt = flow.integration(exported)
        assert "Email each report." not in prompt and "Export CSV only." not in prompt
        (root / "export-contract.txt").write_text(prompt)
    for name, vote, turns, active, fields in cases:
        path = root / name
        if pin == "current":
            await generate(
                name, flow.goal, flow.ac, turns, [flow.keep] + (active or []), vote == "hold"
            )
        if vote == "hold":
            assert not (root / f"{name}.yaml").exists()
            continue
        path.mkdir(exist_ok=True)
        doc = yaml.safe_load((root / f"{name}.yaml").read_text())
        seed = Seed.from_dict(doc)
        assert list(seed.constraints) == [flow.keep] + active
        if pin == "3135":
            prompt = flow.integration(doc)
            assert all(x not in prompt for x in turns if x not in active)
            (path / "contract.txt").write_text(prompt)
            continue
        await flow.exercise(path, "F2", seed, fields)
        result = json.loads((path / f"{pin}-F2.json").read_text())
        assert result["file_ok"] == (pin != "current") and len(result["calls"]) == 5
        for call in result["calls"]:
            assert not call["history"] and not call["unmarked"]
            assert call["rules"] == (
                [] if pin == "current" and call["stage"] != "runner" else [flow.keep] + active
            ), call["rules"]
        if name == "fresh":
            call = result["calls"][-1]
            packet = (
                call["prompt"] + "\n\nbadge.json\n" + json.dumps(call["before"], sort_keys=True)
            )
            (root / f"{pin}-packet.txt").write_text(packet)
            blind = json.loads(Path(__file__).with_name("blind.json").read_text())
            sample = blind["base" if pin == "current" else "scope"]
            assert hashlib.sha256(packet.encode()).hexdigest() == sample["packet"]
            file = path / f"{pin}-blind.json"
            file.write_text(flow.dump(sample["output"]))
            assert (json.loads(file.read_text()) == result["expected"]) == (pin != "current")
            print("packet", sample["packet"])
    print(pin, "OK")


asyncio.run(main())
