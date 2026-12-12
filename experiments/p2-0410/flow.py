"""Offline pin-specific child process. Invoke through run.sh."""

import asyncio
from datetime import UTC, datetime
import hashlib
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import yaml

from ouroboros.core.seed import Seed
from ouroboros.core.types import Result

pin, root = sys.argv[1:]
root = Path(root)
f = json.loads(Path("cases.json").read_text())
goal, keep = f["goal"], f["keep"]
ac = ["The badge opens as JSON.", "Title and frame are ready."]
stamp = datetime(2026, 1, 1, tzinfo=UTC)


def dump(obj):
    return json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def wire(seed):
    doc = yaml.safe_dump(seed.to_dict(), allow_unicode=True, width=500)
    assert Seed.from_dict(yaml.safe_load(doc)) == seed
    return doc


def stable(seed):
    meta = seed.metadata.model_copy(update={"seed_id": "seed_badd00000001", "created_at": stamp})
    return seed.model_copy(update={"metadata": meta})


async def author(before, approved):
    # D5 check.py generate/project, with the old example's vote and oracle replaced.
    from ouroboros.bigbang.interview import InterviewState, InterviewStatus
    from ouroboros.bigbang.session_seed import build_session_context_seed
    from ouroboros.mcp.tools.authoring_handlers import GenerateSeedHandler

    state = InterviewState(
        interview_id="interview-badge", status=InterviewStatus.COMPLETED, ambiguity_score=0.04
    )
    initial = stable(
        build_session_context_seed(
            {"goal": goal, "acceptance_criteria": ac, "constraints": before}
        ).seed
    )
    handler = GenerateSeedHandler(
        interview_engine=Mock(load_state=AsyncMock(return_value=Result.ok(state))),
        seed_generator=Mock(generate=AsyncMock(return_value=Result.ok(initial))),
        llm_adapter=Mock(),
        agent_runtime_backend="codex",
    )
    result = await handler.handle(
        {
            "session_id": state.interview_id,
            "client_gates": ["seed_ready_acceptance_guard", "restate_goal_approved"],
            "approved_constraints": approved,
        }
    )
    assert result.is_ok, result.error
    doc = yaml.safe_load(result.value.content[0].text.split("--- Seed YAML ---\n")[1])
    assert doc == dict(
        yaml.safe_load(wire(initial)), constraints=list(dict.fromkeys(before + approved))
    )
    return {"raw": doc, "D5": dict(doc, constraints=approved)}


def integration(doc):
    from ouroboros.execution.integration_ownership import build_integration_contract
    from ouroboros.orchestrator.coordinator import FileConflict, _build_review_prompt
    from ouroboros.orchestrator.level_context import LevelContext

    seed = Seed.from_dict(yaml.safe_load(wire(Seed.from_dict(doc))))
    contract = build_integration_contract(seed)
    prompt = _build_review_prompt(
        [FileConflict(file_path="(assembled product)", ac_indices=(0, 1))],
        LevelContext(level_number=0),
        0,
        integration_context=contract.to_prompt_text(),
    )
    assert list(contract.constraints) == doc["constraints"]
    assert all(x in prompt for x in contract.constraints)
    return prompt


def ledger(turns):
    from ouroboros.auto.answerer import AutoAnswer, AutoAnswerer, AutoAnswerSource
    from ouroboros.auto.ledger import (
        REQUIRED_SECTIONS,
        LedgerEntry,
        LedgerSource,
        LedgerStatus,
        SeedDraftLedger,
    )
    from ouroboros.auto.ledger_seed import synthesize_seed_from_ledger, with_ledger_carryover
    from ouroboros.auto.requester import requester_answer

    book = SeedDraftLedger.from_goal(goal)
    for section in sorted(set(REQUIRED_SECTIONS) - {"goal"}):
        book.add_entry(
            section,
            LedgerEntry(
                section + ".base",
                "placeholder",
                LedgerSource.ASSUMPTION,
                0.6,
                LedgerStatus.DEFAULTED,
            ),
        )
    book.add_entry(
        "constraints",
        LedgerEntry("sync", keep, LedgerSource.USER_PREFERENCE, 1.0, LedgerStatus.CONFIRMED),
    )
    question = "Badge decoration?"
    entry = LedgerEntry("decor", "draft", LedgerSource.ASSUMPTION, 0.6, LedgerStatus.DEFAULTED)
    draft = AutoAnswer("draft", AutoAnswerSource.ASSUMPTION, 0.6, [("constraints", entry)])
    for i, reply in enumerate(turns, 1):
        AutoAnswerer().apply(
            requester_answer(draft, reply, i, question=question), book, question=question
        )
    book = SeedDraftLedger.from_dict(book.to_dict())
    seed = with_ledger_carryover(synthesize_seed_from_ledger(book), book)
    return stable(seed), [
        e.to_dict() for e in book.sections["constraints"].entries if e.question or e.key == "sync"
    ]


def scope_for(seed):
    from ouroboros.core.seed import SourcedScope

    scope = seed.sourced_scope or SourcedScope(
        goal=goal, constraints=seed.constraints, acceptance_criteria=tuple(ac)
    )
    return seed.model_copy(
        update={
            "sourced_scope": scope.model_copy(
                update={
                    "expected_experience": ("Readable badge.",),
                }
            )
        }
    )


async def main():
    for name, vote, turns, active, fields in f["cases"]:
        assert len(goal + keep + "".join(turns)) <= 500
        if vote == "hold":
            assert fields is active is None
            continue
        assert vote == "simulated" and active is not None
        path = root / name
        path.mkdir(exist_ok=True)
        if pin == "3143":
            docs = await author([keep, turns[0]], [keep] + active)
            (path / "input.json").write_text(dump(docs))
            (path / "archive.json").write_text(
                dump(
                    {
                        "simulated": True,
                        "turns": turns,
                        "superseded_rounds": list(range(1, len(turns))),
                        "projected": [keep] + active,
                    }
                )
            )
            continue
        docs = json.loads((path / "input.json").read_text())
        if pin == "3135":
            for key, doc in docs.items():
                (path / (key + ".txt")).write_text(integration(doc))
            continue
        native, entries = ledger(turns)
        (path / (pin + ".json")).write_text(dump(entries))
        seeds = {k: scope_for(Seed.from_dict(doc)) for k, doc in docs.items()}
        seeds["ledger"] = scope_for(native)
        if pin == "19":
            for k in docs:
                seeds[k + "+quotes"] = seeds[k].model_copy(
                    update={"requester_answers": native.requester_answers}
                )
        for mode, seed in seeds.items():
            await exercise(path, mode, seed, fields)


def read_prompt(prompt):
    rules, history, unmarked = [], [], []
    label = None
    inside = False
    previous = ""
    for line in prompt.splitlines():
        if line.startswith("## "):
            inside = line == "## Constraints"
        if inside and line.startswith("- "):
            rules.append(line[2:])
        if line.startswith(("History [", "Current [")):
            label = line.split()[0]
        if line.startswith("> ") and previous == "Answer:":
            {"History": history, "Current": rules, None: unmarked}[label].append(line[2:])
            label = None
        previous = line
    return rules, history, unmarked


def settings(lines):
    # Deliberately literal first-value worker. No access to expected results.
    result = {}
    for key, val in re.findall(r"\b([a-z]+)=([a-z]+|밤색|회색|솔|눈)", " ".join(lines)):
        result.setdefault(key, val)
    return result


async def exercise(path, mode, seed, fields):
    from ouroboros.mcp.types import ContentType, MCPContentItem, MCPToolResult
    from ouroboros.orchestrator.completion_pass import complete_after_run
    from ouroboros.orchestrator.runner import build_system_prompt, build_task_prompt

    doc = wire(seed)
    restored = Seed.from_dict(yaml.safe_load(doc))
    runner = build_system_prompt(restored, context_pack_enabled=False)
    task = build_task_prompt(restored)
    trace = []
    clean = path.name == "plain" and mode == "D5"
    expected = dict(sync="offline", title="ready", frame="ready", **fields)
    with TemporaryDirectory() as tmp:
        file = Path(tmp) / "badge.json"

        def step(prompt, tools):
            stage = ["runner", "review", "fix", "recheck", "repair"][len(trace)]
            rules, history, unmarked = read_prompt(prompt)
            before = json.loads(file.read_text()) if file.exists() else None
            if stage in ("review", "recheck"):
                missing = [k for k in ("title", "frame") if before.get(k) != "ready"]
                reply = "\n".join("- badge.json missing " + k for k in missing) or "NONE"
            else:
                data = settings(rules + unmarked)
                data["frame" if stage == "runner" else "title"] = "ready"
                if stage == "repair" or clean:
                    data.update(frame="ready", title="ready")
                file.write_text(dump(data))
                reply = "Saved badge.json"
            after = json.loads(file.read_text())
            trace.append(
                {
                    "stage": stage,
                    "prompt": prompt,
                    "tools": tools,
                    "rules": rules,
                    "history": history,
                    "unmarked": unmarked,
                    "before": before,
                    "after": after,
                    "reply": reply,
                }
            )
            return reply

        class Runtime:
            async def execute_task_to_result(self, prompt, tools):
                return Result.ok(SimpleNamespace(final_message=step(prompt, tools)))

            async def aclose(self):
                pass

        step(runner, [])
        run = MCPToolResult(
            content=(MCPContentItem(type=ContentType.TEXT, text="Completed"),),
            meta={"status": "completed", "success": True},
        )
        if clean:
            original = json.loads((path / "input.json").read_text())["D5"]
            skipped = await complete_after_run(
                run,
                seed_content=wire(Seed.from_dict(original)),
                working_dir=Path(tmp),
                runtime_backend="codex",
                runtime_factory=lambda **_kw: Runtime(),
                browser_finder=lambda: None,
            )
            assert skipped is run and len(trace) == 1
        result = await complete_after_run(
            run,
            seed_content=doc,
            working_dir=Path(tmp),
            runtime_backend="codex",
            runtime_factory=lambda **_kw: Runtime(),
            browser_finder=lambda: None,
        )
        record = result.meta["completion_pass"]
        assert len(trace) == (2 if clean else 5), record
        if clean:
            assert record["status"] == "clean"
        else:
            assert (record["status"], record["recheck"], record["repair"]) == (
                "fixed",
                "found",
                "repaired",
            )
        evidence = {
            "task": task,
            "seed": doc,
            "calls": trace,
            "record": record,
            "expected": expected,
            "file_ok": json.loads(file.read_text()) == expected,
        }
        blind = json.loads(Path("blind.json").read_text()).get(f"{path.name}/{pin}-{mode}")
        if blind:
            call = trace[-1]
            packet = (
                call["prompt"]
                + "\n\nbadge.json\n"
                + json.dumps(call["before"], ensure_ascii=False, sort_keys=True)
            )
            assert hashlib.sha256(packet.encode()).hexdigest() == blind["packet"]
            file.write_text(dump(blind["output"]))
            evidence["blind_ok"] = json.loads(file.read_text()) == expected
        (path / f"{pin}-{mode}.json").write_text(dump(evidence))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    asyncio.run(main())
