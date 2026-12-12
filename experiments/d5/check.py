"""Public, closed-world example. No semantic classifier or live approval."""

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, Mock

import yaml

if not __debug__:
    raise RuntimeError("Assertions required")
stage, directory = sys.argv[1:]
out = Path(directory)
raw = Path(__file__).with_name("fixture.json").read_bytes()
assert (
    hashlib.sha256(raw).hexdigest()
    == "08a3b1c9924e6e851d66ed27f5e8e0257ebd1cf2c876f5b72241994afc954486"
)
f = json.loads(raw)
before = list(f["before"].values())
source = f["before"] | f["requests"]
expected = f["expected_after_example_vote"]
# Hand-written example decisions, including links to the original instructions.
rows = {
    "A": ("유지", source["A"], "출력 변경과 양립"),
    "B": ("대체", "", "G가 CSV 전용을 명시적으로 교체"),
    "C": ("대체", "", "H가 보존 기간을 정정"),
    "D": ("철회", "", "I가 발송 의무 해제. 금지로 바꾸지 않음"),
    "E": ("부분 철회", "Encrypt exports.", "J에 따라 암호화만 유지"),
    "F": ("유지", source["F"], "기존 업로드 금지와 로컬 출력 양립"),
    "G": ("정정", "Export JSON only.", "B의 새 형식만 채택"),
    "H": ("정정", "Keep logs for 7 days.", "C의 새 기간만 채택"),
    "I": ("철회 지시", "", "D 처리 근거"),
    "J": ("부분 철회 지시", "", "E 처리 근거"),
    "K": ("의미중복", "", "이 예시에서 사람이 F와 같은 범위로 간주"),
    "L": ("추가", source["L"], "새 시각 표시 요구"),
    "M": ("보류", "", "N과 상충"),
    "N": ("보류", "", "M과 상충. 순서는 승인 증거가 아님"),
}


def decide(table, vote=None):
    assert table.keys() == source.keys()
    assert all(status and why for status, _, why in table.values())
    active = [text for _, text, _ in table.values() if text]
    assert active == expected[:-1]
    if vote is None:
        return None
    assert vote == "M"  # Only the explicit example branch has an oracle.
    return active + [source[vote]]


def reject(fn):
    try:
        fn()
    except AssertionError:
        return
    raise RuntimeError("negative control escaped")


assert decide(rows) is None
reject(lambda: decide({k: v for k, v in rows.items() if k != "K"}))
approved = decide(rows, vote="M")
assert approved == expected
blocked = [s for s in source.values() if s not in approved] + ["sign exports", "30 days", "CSV"]


def clean(text):
    assert all(token not in text for token in blocked)
    assert all(item in text for item in expected)


def dump(data):
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=200)


async def generate():
    from ouroboros.bigbang.interview import InterviewState, InterviewStatus
    from ouroboros.bigbang.session_seed import build_session_context_seed
    from ouroboros.core.types import Result
    from ouroboros.mcp.tools.authoring_handlers import GenerateSeedHandler

    state = InterviewState(
        interview_id="interview-demo", status=InterviewStatus.COMPLETED, ambiguity_score=0.04
    )
    generated = build_session_context_seed(
        dict(goal=f["goal"], acceptance_criteria=f["acceptance_criteria"], constraints=before)
    ).seed
    from datetime import datetime, timezone

    metadata = generated.metadata.model_copy(
        update={
            "seed_id": "seed_d50000000000",
            "created_at": datetime(2026, 1, 1, tzinfo=timezone.utc),
        }
    )
    generated = generated.model_copy(update={"metadata": metadata})
    handler = GenerateSeedHandler(
        interview_engine=Mock(load_state=AsyncMock(return_value=Result.ok(state))),
        seed_generator=Mock(generate=AsyncMock(return_value=Result.ok(generated))),
        llm_adapter=Mock(),
        agent_runtime_backend="codex",
    )
    result = await handler.handle(
        dict(
            session_id=state.interview_id,
            client_gates=["seed_ready_acceptance_guard", "restate_goal_approved"],
            approved_constraints=approved,
        )
    )
    assert result.is_ok, result.error
    candidate = yaml.safe_load(result.value.content[0].text.split("--- Seed YAML ---\n")[1])
    baseline = yaml.safe_load(dump(generated.to_dict()))

    def project(doc):
        # Reject drift anywhere, including non-constraint fields.
        merged = list(dict.fromkeys(before + approved))
        assert doc == dict(baseline, constraints=merged)
        return dict(doc, constraints=approved)

    reject(lambda: project(dict(candidate, constraints=candidate["constraints"] + ["Unknown"])))
    reject(lambda: project(dict(candidate, goal=source["D"])))
    reject(lambda: clean(dump(candidate)))
    (out / "candidate.yaml").write_text(dump(candidate))
    (out / "projected.yaml").write_text(dump(project(candidate)))


def review():
    from ouroboros.core.seed import Seed
    from ouroboros.execution.integration_ownership import build_integration_contract
    from ouroboros.orchestrator.coordinator import FileConflict, _build_review_prompt
    from ouroboros.orchestrator.level_context import LevelContext

    def render(doc):
        seed = Seed.from_dict(doc)
        wire = dump(seed.to_dict())
        restored = Seed.from_dict(yaml.safe_load(wire))
        assert restored == seed
        contract = build_integration_contract(restored)
        context = contract.to_prompt_text()
        prompt = _build_review_prompt(
            [FileConflict(file_path="(assembled product)", ac_indices=(0, 1))],
            LevelContext(level_number=0),
            0,
            integration_context=context,
        )
        return wire, contract, prompt

    doc = yaml.safe_load((out / "projected.yaml").read_text())
    wire, contract, prompt = render(doc)
    assert list(contract.constraints) == doc["constraints"] == expected
    assert list(contract.acceptance_criteria) == f["acceptance_criteria"]
    assert contract.goal == f["goal"]
    clean(wire)
    clean(prompt)
    assert all(prompt.count(item) == 1 for item in expected)
    candidate = (out / "candidate.yaml").read_text()
    dirty = render(yaml.safe_load(candidate))[2]
    assert source["D"] in dirty
    reject(lambda: clean(dirty))
    reject(lambda: clean(render(dict(doc, constraints=expected[:-1]))[2]))
    long = "x" * 4000 + " MUST KEEP"
    _, bounded, shortened = render(dict(doc, constraints=[long]))
    assert len(bounded.constraints[0]) == 4000 and "MUST KEEP" not in shortened

    table = ["|ID|원문|판정|승인 문장|근거|", "|---|---|---|---|---|"]
    archive = []
    for key, (status, text, why) in rows.items():
        table.append(f"|{key}|{source[key]}|{status}|{text or '—'}|{why}|")
        if source[key] != text and status != "보류":
            archive.append(f"- {key} [{status}] {source[key]} → {why}")
    archive.append(f"- N [가상 투표에서만 기각] {source['N']} → M 선택")
    report = [
        "# D5 공개 재현 • 실제 승인 없음",
        "## 정정 전 (생성기 대역 A–F)",
        "~~~yaml\n"
        + dump(
            dict(goal=f["goal"], acceptance_criteria=f["acceptance_criteria"], constraints=before)
        )
        + "~~~",
        "## 외부 승인표 • 수기 예시 (G–N은 요청 순서)",
        "\n".join(table),
        "**HOLD** M/N 미결. 이 상태의 실행 Seed와 프롬프트는 생성하지 않는다.",
        "## 별도 가상 투표 • M 채택, N 기각",
        "예시 검토자가 압축을 선택했다고 가정한다. 이후 결과는 이 분기만 해당한다.",
        "## 폐기·정정 원문 기록 (외부 전용)",
        "\n".join(archive),
        "## #3143 후보 • 실행 금지",
        "~~~yaml\n" + candidate + "~~~",
        "## 정제 Seed • #3135 왕복",
        "~~~yaml\n" + wire + "~~~",
        "## 최종 coordinator review prompt",
        "~~~text\n" + prompt + "\n~~~",
    ]
    (out / "report.md").write_text("\n\n".join(report) + "\n")


if stage == "3143":
    asyncio.run(generate())
elif stage == "3135":
    review()
else:
    raise ValueError(stage)
