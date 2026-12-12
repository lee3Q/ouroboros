"""Standalone check. Run with PYTHONPATH pointing at the selected src tree."""

import argparse
from itertools import combinations
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from model import CASES, Q, generate, key, oracle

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
from ouroboros.auto.requester import _parse_reply, requester_answer
from ouroboros.auto.state import AutoPipelineState, AutoStore
from ouroboros.core.seed import Seed

GOAL = "Build a local table viewer."


class Difference(AssertionError):
    def __init__(self, stage, expected, observed):
        self.stage = stage
        super().__init__(f"{stage}: expected {expected!r}, observed {observed!r}")


def compare(stage, expected, observed):
    if expected != observed:
        raise Difference(stage, expected, observed)


def draft(name):
    return LedgerEntry(name, "draft", LedgerSource.ASSUMPTION, 0.6, LedgerStatus.DEFAULTED)


def record(ledger, turn, event):
    question = Q[event.q]
    updates = [(s, draft(key(event.q, s))) for s in event.sections]
    proposal = AutoAnswer("draft", AutoAnswerSource.ASSUMPTION, 0.6, updates)
    parsed = _parse_reply(json.dumps({"answer": event.answer}), 0)
    compare("JSON input", event.answer, parsed.answer)
    reply = requester_answer(proposal, parsed.answer, turn, question=question)
    AutoAnswerer().apply(reply, ledger, question=question)


def check_ledger(ledger, history, legacy):
    expected = []
    for question, answer, decisions in history:
        for (section, name), d in decisions.items():
            expected.append(
                (
                    section,
                    name,
                    question,
                    answer,
                    d["status"],
                    None if legacy else d["round_number"],
                    "user_preference",
                    "user_confirmed",
                )
            )
    actual = []
    for section, data in ledger.to_dict()["sections"].items():
        for e in data["entries"]:
            if e["key"].endswith(".requester"):
                actual.append(
                    (
                        section,
                        e["key"],
                        e.get("question"),
                        e["value"],
                        e["status"],
                        e.get("requester_round"),
                        e["source"],
                        e.get("provenance"),
                    )
                )
    # Stable sort preserves order within each slot.
    compare("ledger", sorted(expected, key=lambda r: r[:2]), sorted(actual, key=lambda r: r[:2]))


def check_seed(stage, seed, expected, legacy):
    items = seed.to_dict().get("requester_answers", [])
    compare(
        stage + "/quotes",
        [(q, a) for q, a, _ in expected],
        [(item["question"], item["answer"]) for item in items],
    )
    if not legacy:
        for item, (_, _, wanted) in zip(items, expected, strict=True):
            decisions = item.get("decisions", [])
            compare(stage + "/count", len(wanted), len(decisions))
            compare(
                stage + "/authority",
                wanted,
                {
                    (d["section"], d["key"]): {
                        k: d[k] for k in ("status", "round_number", "revision")
                    }
                    for d in decisions
                },
            )


def run(trace, legacy=False):
    expected = [oracle(trace[:n]) for n in range(1, len(trace) + 1)]
    ledger = SeedDraftLedger.from_goal(GOAL)
    for s in REQUIRED_SECTIONS:
        if s != "goal":
            ledger.add_entry(s, draft(s + ".default"))
    uninterrupted = SeedDraftLedger.from_dict(ledger.to_dict())
    previous = None
    with TemporaryDirectory() as directory:
        root = Path(directory)
        state = AutoPipelineState(goal=GOAL, cwd=directory)
        for turn, (event, history) in enumerate(zip(trace, expected, strict=True), 1):
            record(uninterrupted, turn, event)
            record(ledger, turn, event)
            check_ledger(ledger, history, legacy)
            state.ledger = ledger.to_dict()
            AutoStore(root).save(state)
            state = AutoStore(root).load(state.auto_session_id)
            ledger = SeedDraftLedger.from_dict(state.ledger)
            check_ledger(ledger, history, legacy)
            compare("resume", uninterrupted.to_dict(), ledger.to_dict())
            fresh = synthesize_seed_from_ledger(ledger)
            check_seed("synthesis", fresh, history, legacy)
            restored = Seed.from_dict(fresh.to_dict())
            check_seed("dict", restored, history, legacy)
            merged = with_ledger_carryover(previous or restored, ledger)
            check_seed("refresh", merged, history, legacy)
            disk = load_seed(save_seed(merged, seeds_dir=root))
            previous = with_ledger_carryover(disk, ledger)
            try:
                check_seed("yaml", disk, history, legacy)
            except Difference as error:
                try:
                    check_seed("remerge", previous, history, legacy)
                except Difference as second:
                    error.args = (
                        f"{error}; {second}; decisions={previous.to_dict()['requester_answers']!r}",
                    )
                raise
            check_seed("remerge", previous, history, legacy)


def failure(trace, legacy):
    try:
        run(trace, legacy)
    except Difference as error:
        return error
    return None


def minimize(trace, stage, legacy):
    for length in range(1, len(trace) + 1):
        for sub in combinations(trace, length):
            issue = failure(sub, legacy)
            if issue and issue.stage == stage:
                return sub, issue
    raise AssertionError("non-reproducible difference")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--before", action="store_true", help="#5 quote-only Seed schema")
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("cases", nargs="*")
    args = parser.parse_args()
    if ("requester_round" in LedgerEntry.__dataclass_fields__) == args.before:
        parser.error("Check PYTHONPATH. Use --before only with the #5 schema.")
    failed = 0
    if not args.before and not args.generate and not args.cases:
        # An older quote has no section authority or global chronology.
        old = SeedDraftLedger.from_goal(GOAL)
        for section in REQUIRED_SECTIONS:
            if section != "goal":
                old.add_entry(section, draft(section + ".default"))
        data = synthesize_seed_from_ledger(old).to_dict()
        quotes = [{"question": "Rows?", "answer": "10 rows"}]
        data["requester_answers"] = quotes
        compare("legacy", quotes, Seed.from_dict(data).to_dict()["requester_answers"])
        print("legacy PASS")
    for name in args.cases or ([] if args.generate else CASES):
        issue = failure(CASES[name], args.before)
        print(name, issue or "PASS")
        failed += bool(issue)
    if args.generate:
        found = {}
        counts = {}
        total = 0
        for trace in generate():
            total += 1
            issue = failure(trace, args.before)
            if issue:
                failed += 1
                counts[issue.stage] = counts.get(issue.stage, 0) + 1
                if issue.stage not in found:
                    found[issue.stage] = minimize(trace, issue.stage, args.before)
        for stage, (sub, issue) in found.items():
            print(stage, "shortest failing subsequence of first witness", sub, issue)
        print(total, "generated, first differences", counts)
    return int(bool(failed))


if __name__ == "__main__":
    raise SystemExit(main())
