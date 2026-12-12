"""Exercise the on-disk Auto Seed boundary, including a second ledger merge."""

from pathlib import Path

import pytest
import yaml

from ouroboros.auto.adapters import load_seed, save_seed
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
from ouroboros.orchestrator.runner import build_system_prompt, build_task_prompt


def _ledger(answer: str) -> SeedDraftLedger:
    ledger = SeedDraftLedger.from_goal("Build a local table viewer.")
    updates = []
    for section in REQUIRED_SECTIONS:
        if section == "goal":
            continue
        entry = LedgerEntry(section, "draft", LedgerSource.ASSUMPTION, 0.6, LedgerStatus.DEFAULTED)
        ledger.add_entry(section, entry)
        if section in ("constraints", "acceptance_criteria"):
            updates.append((section, entry))
    draft = AutoAnswer("draft", AutoAnswerSource.ASSUMPTION, 0.6, updates)
    reply = requester_answer(draft, answer, 1, question="Rows?")
    AutoAnswerer().apply(reply, ledger, question="Rows?")
    return ledger


@pytest.mark.parametrize(
    "answer",
    [
        "a b",
        "a\x85b",
        "a\u2028b",
        "a\u2029b",
        "a\nb",
        "a\rb",
        "a\r\nb",
        "a\vb",
        "a\fb",
        "a\x85\x85b",
        r"a\Nb",
        "한글 '👩‍💻' \"é\" e\u0301",
    ],
)
def test_disk_and_remerge_preserve_one_reply_per_turn(tmp_path: Path, answer: str) -> None:
    ledger = _ledger(answer)
    seed = synthesize_seed_from_ledger(ledger)
    expected = seed.to_dict()
    (reply,) = expected["requester_answers"]
    assert reply["answer"] == answer
    assert sorted(d["section"] for d in reply["decisions"]) == [
        "acceptance_criteria",
        "constraints",
    ]
    restored = load_seed(save_seed(seed, seeds_dir=tmp_path))
    merged = with_ledger_carryover(restored, ledger)
    assert merged.to_dict()["requester_answers"] == [reply]
    assert restored.to_dict() == expected


def test_legacy_quotes_without_decisions(tmp_path: Path) -> None:
    data = synthesize_seed_from_ledger(_ledger("10")).to_dict()
    quotes = [{"question": "행\x85수?", "answer": "한글\x85'10'"}]
    data["requester_answers"] = quotes
    restored = load_seed(save_seed(Seed.from_dict(data), seeds_dir=tmp_path))
    assert restored.to_dict()["requester_answers"] == quotes


def test_runner_and_recheck_keep_sourced_conditions(tmp_path: Path) -> None:
    ledger = _ledger("a\x85b")
    data = with_ledger_carryover(synthesize_seed_from_ledger(ledger), ledger).to_dict()
    constraint = "Keep a\x85b"
    criterion = "Show c\x85d"
    data["sourced_scope"].update(constraints=[constraint], acceptance_criteria=[criterion])
    seed = Seed.from_dict(data)
    restored = load_seed(save_seed(seed, seeds_dir=tmp_path))
    system = build_system_prompt(restored, context_pack_enabled=False)
    recheck = build_recheck_prompt(restored)
    assert constraint in system and constraint in recheck
    assert criterion in build_task_prompt(restored) and criterion in recheck
    # The Markdown renderer quotes each logical line separately.
    for prompt in (system, recheck):
        assert "Answer:\n> a\n> b" in prompt


def test_load_seed_rejects_python_tags(tmp_path: Path) -> None:
    path = tmp_path / "unsafe.yaml"
    path.write_text("goal: !!python/tuple [a, b]", encoding="utf-8")
    with pytest.raises(yaml.constructor.ConstructorError):
        load_seed(path)
