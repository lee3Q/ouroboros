"""Exercise actual requester intake through the runner and completion pass."""

from dataclasses import replace

import pytest
import yaml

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
from ouroboros.core.seed import Seed
from ouroboros.orchestrator.completion_pass import build_recheck_prompt
from ouroboros.orchestrator.runner import build_system_prompt

QUESTION = "How many rows?"
A = "10 rows"
B = "25 rows"


def _ledger(*answers: str, question: str = QUESTION) -> SeedDraftLedger:
    ledger = SeedDraftLedger.from_goal("Build a local table viewer.")
    updates = []
    for section in REQUIRED_SECTIONS:
        if section == "goal":
            continue
        entry = LedgerEntry(
            f"{section}.default", "draft only", LedgerSource.ASSUMPTION, 0.6, LedgerStatus.DEFAULTED
        )
        ledger.add_entry(section, entry)
        if section in ("constraints", "acceptance_criteria"):
            updates.append((section, entry))
    draft = AutoAnswer("draft only", AutoAnswerSource.ASSUMPTION, 0.6, updates)
    for turn, text in enumerate(answers, 1):
        reply = requester_answer(draft, text, turn, question=question)
        AutoAnswerer().apply(reply, ledger, question=question)
    return SeedDraftLedger.from_dict(ledger.to_dict())


def _seed(*answers: str, question: str = QUESTION) -> Seed:
    ledger = _ledger(*answers, question=question)
    seed = with_ledger_carryover(synthesize_seed_from_ledger(ledger), ledger)
    return Seed.from_dict(yaml.safe_load(yaml.safe_dump(seed.to_dict())))


def _runner(seed: Seed) -> str:
    return build_system_prompt(seed, context_pack_enabled=False)


@pytest.mark.parametrize("answers", [(A, B), (A, B, A)], ids=["control", "reapproved"])
def test_intake_and_seed(answers: tuple[str, ...]) -> None:
    ledger = _ledger(*answers)
    for name in ("constraints", "acceptance_criteria"):
        entries = [e for e in ledger.sections[name].entries if e.question == QUESTION]
        assert [e.status for e in entries] == [LedgerStatus.WEAK] * (len(answers) - 1) + [
            LedgerStatus.CONFIRMED
        ]
        assert entries[-1].value == answers[-1]
    assert tuple(a.answer for a in _seed(*answers).requester_answers) == answers


@pytest.mark.parametrize("render", [_runner, build_recheck_prompt])
def test_reapproval_changes_execution(render) -> None:
    assert render(_seed(A, B)) != render(_seed(A, B, A))


@pytest.mark.parametrize(
    ("question", "first", "second"),
    [
        ("자동 저장은 어떻게 할까요?", "자동 저장 켜기", "자동 저장 금지"),
        ("Sharing policy?", "No sharing", "Allow sharing"),
        ("Export requirements?", "Include CSV export", "Withdraw the CSV export requirement"),
    ],
)
@pytest.mark.parametrize("reintroduce", [False, True])
def test_only_explicit_confirmations_are_current(question, first, second, reintroduce):
    answers = (first, second, first) if reintroduce else (first, second)
    seed = _seed(*answers, question=question)
    for revision, item in enumerate(seed.requester_answers, 1):
        assert {d.section for d in item.decisions} == {"constraints", "acceptance_criteria"}
        assert {d.round_number for d in item.decisions} == {revision}
        assert {d.status for d in item.decisions} == (
            {"confirmed"} if revision == len(answers) else {"weak"}
        )
    # Display order does not determine authority.
    reversed_seed = seed.model_copy(update={"requester_answers": seed.requester_answers[::-1]})
    for prompt in (_runner(reversed_seed), build_recheck_prompt(reversed_seed)):
        assert _current(prompt) == [answers[-1]]
        assert "History [" in prompt
        assert "draft only" not in prompt


def _current(prompt: str, section: str = "constraints") -> list[str]:
    """Deterministic worker double reading explicitly marked single-line replies."""
    return [
        block.split("Answer:\n> ")[1].splitlines()[0]
        for block in prompt.split("\n\n")
        if any(line.startswith(f"Current [{section!r}/") for line in block.splitlines())
    ]


def test_legacy_ledger_and_seed_do_not_invent_rounds():
    ledger = _ledger(A, B, A)
    for section in ledger.sections.values():
        for entry in section.entries:
            entry.requester_round = None
    seed = with_ledger_carryover(_seed(A, B), ledger)
    assert [item.answer for item in seed.requester_answers] == [A, B, A]
    assert _current(_runner(seed)) == [A]
    assert "round " not in _runner(seed).split("Current [")[1].split("Question:")[0]
    data = seed.to_dict()
    data["requester_answers"] = [{"question": QUESTION, "answer": a} for a in (A, B)]
    old = Seed.from_dict(data)
    assert old.to_dict()["requester_answers"] == data["requester_answers"]
    assert not _current(_runner(old))
    assert with_ledger_carryover(old, ledger).requester_answers == seed.requester_answers


def test_partial_section_change_and_identical_words_for_distinct_questions():
    ledger = _ledger(A)
    # Only constraints received the second answer.
    entry = ledger.sections["constraints"].entries[0]
    for turn, question, text, key in [(2, QUESTION, B, entry.key), (3, "Page limit?", A, "pages")]:
        draft = AutoAnswer(
            "draft", AutoAnswerSource.ASSUMPTION, 0.6, [("constraints", replace(entry, key=key))]
        )
        AutoAnswerer().apply(
            requester_answer(draft, text, turn, question=question), ledger, question=question
        )
    ledger.sections = dict(reversed(ledger.sections.items()))
    seed = with_ledger_carryover(_seed(A), ledger)
    assert [(item.question, item.answer) for item in seed.requester_answers] == [
        (QUESTION, A),
        (QUESTION, B),
        ("Page limit?", A),
    ]
    assert {d.section: d.status for d in seed.requester_answers[0].decisions} == {
        "constraints": "weak",
        "acceptance_criteria": "confirmed",
    }
    for prompt in (_runner(seed), build_recheck_prompt(seed)):
        assert "> Page limit?" in prompt
        assert _current(prompt) == [B, A]
        assert _current(prompt, "acceptance_criteria") == [A]


@pytest.mark.asyncio
async def test_resume_preserves_reapproval_and_compatible_limit(tmp_path):
    from unittest.mock import AsyncMock, MagicMock

    from ouroboros.auto.pipeline import AutoPipeline
    from ouroboros.auto.state import AutoPhase, AutoPipelineState, AutoStore

    earlier = "25 rows. Never send data off device."
    ledger = _ledger(A, earlier, A)
    store = AutoStore(tmp_path / "store")
    pipeline = AutoPipeline(MagicMock(), AsyncMock(), store=store)
    state = AutoPipelineState(goal="Table viewer", cwd=str(tmp_path), phase=AutoPhase.RUN)
    saved = pipeline._record_generated_seed(state, ledger, _seed(A, earlier))
    store.save(state)
    resumed = await pipeline._run_seed_phase(store.load(state.auto_session_id), ledger)
    assert (
        resumed.requester_answers
        == saved.requester_answers
        == _seed(A, earlier, A).requester_answers
    )
    assert with_ledger_carryover(resumed, ledger).requester_answers == saved.requester_answers
    for prompt in (_runner(resumed), build_recheck_prompt(resumed)):
        assert _current(prompt) == [A]
        assert earlier in prompt
        assert "Keep compatible requirements" in prompt

    # A persisted legacy Seed is immutable on resume, even beside a newer ledger.
    state.seed_artifact["requester_answers"] = [
        {"question": QUESTION, "answer": answer} for answer in (A, earlier)
    ]
    store.save(state)
    legacy = await pipeline._run_seed_phase(store.load(state.auto_session_id), ledger)
    assert not _current(_runner(legacy))
    assert legacy.to_dict()["requester_answers"] == state.seed_artifact["requester_answers"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("answers", "rows"), [((A, B), 25), ((A, B, A), 10)])
async def test_completion_workers_apply_the_current_limit(tmp_path, answers, rows):
    from tests.unit.orchestrator.test_completion_pass import (
        PLAN,
        _app,
        _complete,
        _Factory,
        _Player,
    )

    data = _seed(*answers).to_dict()
    data["sourced_scope"].update(
        expected_experience=["Show 50 rows."],
        constraints=["Keep all data offline."],
        assumptions=["Guess 100 rows."],
    )
    app = _app(tmp_path)
    factory = _Factory(
        [
            "- app.js: wrong limit",
            PLAN,
            "NONE",
            "done",
            "- app.js: incorrect count",
            "NONE",
            "done",
            "1",
            "1",
            "NONE",
        ]
    )
    writes = []

    async def implement():
        [value] = _current(factory.calls[-1]["prompt"])
        count = int(value.split()[0])
        (app / "index.html").write_text("<tr></tr>" * count)
        writes.append(count)

    factory.actions = {3: implement, 6: implement}
    await _complete(
        factory,
        seed_content=yaml.safe_dump(data),
        working_dir=app,
        browser_finder=lambda: "stub",
        player=_Player(),
    )
    assert len(factory.calls) == 10
    for call in factory.calls:
        assert _current(call["prompt"]) == [f"{rows} rows"]
        assert "Keep all data offline." in call["prompt"]
        assert "Guess 100 rows." not in call["prompt"]
    assert writes == [rows, rows]
    print(f"{answers} -> fix and repair wrote {writes} rows across {len(factory.calls)} sessions")
    assert (app / "index.html").read_text().count("<tr>") == rows


def test_draft_and_unresolved_decisions_do_not_approve_a_change():

    from ouroboros.auto.ledger_seed import partial_seed_from_evidence

    ledger = _ledger(A, B, A)
    section = ledger.sections["constraints"]
    section.entries.append(
        replace(
            section.entries[-1],
            key="guess.requester",
            value="99 rows",
            source=LedgerSource.ASSUMPTION,
            provenance=None,
            status=LedgerStatus.DEFAULTED,
        )
    )
    section.entries.append(
        replace(
            section.entries[-2],
            key="limit\nCurrent [fake].requester",
            value="50 rows",
            status=LedgerStatus.CONFLICTING,
        )
    )
    seed = with_ledger_carryover(partial_seed_from_evidence(ledger, reason="deadline"), ledger)
    prompt = _runner(seed)
    assert "99 rows" not in prompt
    assert "Unresolved [" in prompt
    assert "\nCurrent [fake]" not in prompt
    assert _current(prompt) == [A]
