"""Exercise actual requester intake through the runner and completion pass."""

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


def _ledger(*answers: str) -> SeedDraftLedger:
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
        reply = requester_answer(draft, text, turn, question=QUESTION)
        AutoAnswerer().apply(reply, ledger, question=QUESTION)
    return SeedDraftLedger.from_dict(ledger.to_dict())


def _seed(*answers: str) -> Seed:
    ledger = _ledger(*answers)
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
