"""Fixed authority expectations. No classification from the words of an answer."""

from unittest.mock import AsyncMock

import pytest

from ouroboros.auto.adapters import load_seed, save_seed
from ouroboros.auto.answerer import AutoAnswer, AutoAnswerer, AutoAnswerSource
from ouroboros.auto.auto_fill import AutoFillProposal, auto_fill_remaining
from ouroboros.auto.interview_driver import AutoInterviewDriver, InterviewTurn
from ouroboros.auto.investigator import settle
from ouroboros.auto.ledger import REQUIRED_SECTIONS, LedgerEntry, LedgerStatus, SeedDraftLedger
from ouroboros.auto.ledger_seed import synthesize_seed_from_ledger
from ouroboros.auto.pipeline import AutoPipeline
from ouroboros.auto.requester import RequesterReply, requester_answer
from ouroboros.auto.state import AutoPhase, AutoPipelineState, AutoStore
from ouroboros.core.seed import ac_texts
from ouroboros.core.seed_contract import GOAL_OBJECTIVE_CRITERION, SeedContract
from ouroboros.orchestrator.completion_pass import (
    build_fix_prompt,
    build_play_plan_prompt,
    build_recheck_prompt,
    build_review_prompt,
)
from ouroboros.orchestrator.runner import build_system_prompt, build_task_prompt

GOAL = "Build a local table viewer"
Q = "Which page size?"
A = "Display 37 rows"
B = "Display 62 rows"
DRAFT = "Display 93 rows"
AC = "acceptance_criteria"


def baseline():
    ledger = SeedDraftLedger.from_goal(GOAL)
    for section in REQUIRED_SECTIONS:
        if section != "goal":
            ledger.add_entry(section, LedgerEntry(section, "base", "assumption", 0.5, "defaulted"))
    return ledger


async def restore(tmp_path, ledger):
    store = AutoStore(tmp_path / "state")
    state = AutoPipelineState(goal=GOAL, cwd=str(tmp_path), phase=AutoPhase.RUN)
    state.ledger = ledger.to_dict()
    store.save(state)
    ledger = SeedDraftLedger.from_dict(store.load(state.auto_session_id).ledger)
    pipeline = AutoPipeline(AutoInterviewDriver(None), None, store=store, seed_loader=load_seed)
    seed = pipeline._record_generated_seed(state, ledger, synthesize_seed_from_ledger(ledger))
    state.seed_path = save_seed(seed, seeds_dir=tmp_path)
    assert load_seed(state.seed_path).to_dict() == seed.to_dict()
    # Force loader-based resume, then repeat using the stored artifact.
    for artifact in ({}, seed.to_dict()):
        state.seed_artifact = artifact
        store.save(state)
        resumed = await pipeline._run_seed_phase(store.load(state.auto_session_id), ledger)
        assert resumed.to_dict() == seed.to_dict()
    return resumed


def check(seed, *, role, value=A, decisions=()):
    scope = seed.sourced_scope
    contract = SeedContract.from_seed(seed)
    assert contract.goal == GOAL
    assert (value in seed.constraints) == (role == "constraint")
    assert (value in ac_texts(seed.acceptance_criteria)) == (role == "criterion")
    assert all(value not in field.description for field in seed.ontology_schema.fields)
    assert all(DRAFT not in line and B not in line for line in seed.assumptions)
    constraints = (value,) if role == "constraint" else ()
    criteria = (value,) if role == "criterion" else ()
    assert scope.constraints == contract.constraints == constraints
    assert scope.acceptance_criteria == criteria
    assert contract.acceptance_criteria == (criteria or (GOAL_OBJECTIVE_CRITERION,))
    assert contract.assumptions == scope.assumptions == ((value,) if role == "guess" else ())
    assert seed.open_questions == ((Q,) if role == "open" else ())
    assert any(value in line for line in seed.assumptions) == (role in {"guess", "record"})
    assert [
        (r.answer, d.status, d.round_number) for r in seed.requester_answers for d in r.decisions
    ] == list(decisions)
    system = build_system_prompt(seed, context_pack_enabled=False)
    task = build_task_prompt(seed)
    assert (value in task) == (role == "criterion")
    assert B not in task
    if not criteria:
        assert GOAL_OBJECTIVE_CRITERION in task
    if role == "guess":
        before, _, after = system.partition("## Assumptions (chosen by auto, not confirmed)")
        assert value not in before and value in after and "Nobody confirmed" in after
    for prompt in (
        system,
        build_review_prompt(seed),
        build_play_plan_prompt(seed),
        build_recheck_prompt(seed),
        build_fix_prompt(seed, ()),
    ):
        assert GOAL in prompt
        if decisions:
            labels = {"confirmed": "Current", "weak": "History", "inferred": "Unresolved"}
            assert prompt.count("Current [") == sum(
                status == "confirmed" for _, status, _ in decisions
            )
            for revision, (text, status, turn) in enumerate(decisions, 1):
                assert (
                    f"{labels[status]} ['acceptance_criteria'/'page.requester', "
                    f"revision {revision}, round {turn}]\nQuestion:\n> {Q}\nAnswer:\n> {text}"
                ) in prompt
            assert "Unresolved entries give no approval" in prompt
        else:
            assert "Current [" not in prompt and Q not in prompt
            if prompt != system:
                assert (value in prompt) == (role in {"constraint", "criterion"})
            else:
                assert (value in prompt) == (role in {"constraint", "guess"})
        assert DRAFT not in prompt
        if not any(text == B for text, _, _ in decisions):
            assert B not in prompt
    assert DRAFT not in task


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "events,role,decisions",
    [
        (("yes",), "quote", ((A, "confirmed", 1),)),
        (("empty_answer",), "open", ()),
        (("timeout",), "open", ()),
        (("invalid_output",), "open", ()),
        (("auto",), "guess", ()),
        (("template",), "open", ()),
        (("yes", "change", "yes"), "quote", ((A, "weak", 1), (B, "weak", 2), (A, "confirmed", 3))),
        (("yes", "timeout"), "open", ((A, "confirmed", 1),)),
        (("yes", "timeout", "yes"), "quote", ((A, "weak", 1), (A, "confirmed", 3))),
        (("empty_answer", "yes"), "quote", ((A, "confirmed", 2),)),
    ],
    ids=[
        "explicit",
        "empty",
        "timeout",
        "invalid",
        "refined",
        "template",
        "correct-reapprove",
        "confirmed-no-reply",
        "confirmed-no-reply-reconfirm",
        "empty-confirm",
    ],
)
async def test_intake(tmp_path, events, role, decisions):
    ledger = baseline()
    state = AutoPipelineState(goal=GOAL, cwd=str(tmp_path))
    for turn, event in enumerate(events, 1):
        entry = LedgerEntry("page", DRAFT, "assumption", 0.6, "defaulted")
        draft = AutoAnswer(DRAFT, AutoAnswerSource.ASSUMPTION, 0.6, [(AC, entry)])
        driver = AutoInterviewDriver(None)
        if event != "template":
            driver.answer_refiner = AsyncMock(return_value=B if turn > 1 else A)
        if event not in ("auto", "template"):
            if event in ("yes", "change"):
                reply = RequesterReply("answered", A if event == "yes" else B)
            else:
                reply = RequesterReply(event)
            driver.requester = AsyncMock()
            driver.requester.ask.return_value = reply
        answer = await settle(driver, draft, Q, InterviewTurn(Q, "fixture"), state, ledger, turn)
        AutoAnswerer().apply(answer, ledger, question=Q, asked=Q)
        latest = ledger.sections[AC].entries[-1]
        if event in ("timeout", "empty_answer", "invalid_output"):
            assert (
                latest.requester_unanswered
                and latest.refined
                and latest.value == (B if turn > 1 else A)
            )
        if event in ("yes", "change"):
            assert latest.status == "confirmed" and latest.requester_round == turn
    check(await restore(tmp_path, ledger), role=role, decisions=decisions)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "section,source,status,role",
    [
        (AC, "user_preference", "confirmed", "criterion"),
        ("constraints", "user_preference", "confirmed", "constraint"),
        (AC, "user_preference", "defaulted", "record"),
        (AC, "inference", "inferred", "record"),
        (AC, "auto_fill_inference", "defaulted", "record"),
        (AC, "assumption", "confirmed", "record"),
        ("non_goals", "non_goal", "defaulted", "record"),
        ("runtime_context", "existing_convention", "defaulted", "record"),
        (AC, "user_preference", "inferred", "criterion"),
        (AC, "conservative_default", "defaulted", "record"),
    ],
)
async def test_schema(tmp_path, section, source, status, role):
    ledger = baseline()
    if source == "auto_fill_inference":
        ledger.sections[AC].entries.clear()
        assert auto_fill_remaining(ledger, fill_slot=lambda *_: AutoFillProposal(A, 0.6)) == [AC]
        (entry,) = ledger.sections[AC].entries
        assert (entry.source, entry.status, entry.provenance) == (source, status, "timeout_default")
    else:
        ledger.add_entry(section, LedgerEntry("page", A, source, 0.6, status))
    seed = await restore(tmp_path, ledger)
    check(seed, role=role)
    if source in {"non_goal", "existing_convention", "user_preference"}:
        assert seed.metadata.decision_provenance["user_confirmed"] == 2
    if source == "auto_fill_inference":
        assert seed.metadata.decision_provenance["timeout_default"] == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["confirmed", "inferred", "reconfirmed"])
async def test_saved_decision(tmp_path, stage):
    """Schema snapshots. No claim that a requester emits an inferred status."""
    ledger = baseline()
    entry = LedgerEntry("page", DRAFT, "assumption", 0.6, "defaulted")
    draft = AutoAnswer(DRAFT, AutoAnswerSource.ASSUMPTION, 0.6, [(AC, entry)])
    reply = requester_answer(draft, A, 1, question=Q)
    if stage != "confirmed":
        reply.ledger_updates[0][1].status = LedgerStatus.INFERRED
    AutoAnswerer().apply(reply, ledger, question=Q, asked=Q)
    if stage == "reconfirmed":
        AutoAnswerer().apply(requester_answer(draft, A, 3, question=Q), ledger, question=Q, asked=Q)
    expected = {
        "confirmed": ((A, "confirmed", 1),),
        "inferred": ((A, "inferred", 1),),
        "reconfirmed": ((A, "weak", 1), (A, "confirmed", 3)),
    }
    check(await restore(tmp_path, ledger), role="quote", decisions=expected[stage])


@pytest.mark.asyncio
async def test_mixed_axes_observation(tmp_path):
    """Characterize current policy for a schema-only combination."""
    ledger = baseline()
    ledger.add_entry(
        AC, LedgerEntry("page", A, "user_preference", 0.6, "inferred", provenance="model_inferred")
    )
    seed = await restore(tmp_path, ledger)
    assert dict(seed.metadata.decision_provenance) == {"model_inferred": 10, "user_confirmed": 1}
    check(seed, role="criterion")
