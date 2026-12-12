"""Matched interview transcripts. Real storage and Seed construction, scripted providers.

Measure presentations for the specified questions only. The simulated host displays
a full page and collects explicit independence confirmation with the answers.
Seed parity covers listed-order selections under the fixture extractor. Explicit
selection order, live model behavior, UI performance and closure are distinct concerns.
"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from ouroboros.bigbang.ambiguity import AmbiguityScorer
from ouroboros.bigbang.interview import InterviewEngine
from ouroboros.bigbang.seed_generator import SeedGenerator
from ouroboros.core.types import Result
from ouroboros.interview_adapters.first_question import parse_selection_text, selected_answers
from ouroboros.mcp.tools.authoring_handlers import InterviewHandler

_COLUMNS = ("Order ID", "Item count", "Order total")
_BINARY = {f"Add {column}?": column for column in _COLUMNS}
_MULTI = "Which extra columns? Select all that apply, or none."
_RUNTIME = "Where should it work?"
_PRIVACY = "How should personal details be handled?"


def _item(question, choices, dimension="scope"):
    return {
        "presentation": {
            "question": question,
            "choices": choices,
            "direct_input_label": "Or type another answer",
            "multi_select": question == _MULTI,
        },
        "dimension": dimension,
        "recommended_index": 1,
        "depends_on": [],
    }


def _questions(multi):
    fields = [_item(_MULTI, _COLUMNS)] if multi else [_item(q, ["Yes", "No"]) for q in _BINARY]
    return [
        *fields,
        _item(_RUNTIME, ["Online", "Offline"], "context"),
        _item(_PRIVACY, ["Mask them", "Keep them"], "constraint"),
    ]


def _fixture(path, outputs):
    adapter = SimpleNamespace(
        complete=AsyncMock(side_effect=[Result.ok(SimpleNamespace(content=o)) for o in outputs])
    )
    engine = InterviewEngine(llm_adapter=adapter, state_dir=path, model="synthetic")
    handler = InterviewHandler(interview_engine=engine, llm_adapter=adapter, data_dir=path)
    handler._create_interview_engine = lambda: (engine, adapter)
    return engine, handler, adapter


async def _one_at_a_time(path, goal, questions, answers):
    presentations = [q["presentation"] for q in questions]
    outputs = [json.dumps(p) if p["multi_select"] else p["question"] for p in presentations]
    engine, _, adapter = _fixture(path, outputs)
    state = (await engine.start_interview(goal, cwd=str(path))).value
    prompts = []
    for item, answer in zip(presentations, answers, strict=True):
        if item["multi_select"]:
            presentation = (
                await engine.ask_structured_first_question(state, multi_select=True)
            ).value
            prompt = presentation.question
            answer = selected_answers(presentation, parse_selection_text(answer))
        else:
            prompt = (await engine.ask_next_question(state)).value
        prompts.append(prompt)
        assert (await engine.record_response(state, answer, prompt)).is_ok
    assert adapter.complete.await_count == len(prompts)
    assert (await engine.save_state(state)).is_ok
    return (await engine.load_state(state.interview_id)).value, len(prompts)


async def _batch(path, goal, questions, labels, *, capacity=5):
    engine, handler, adapter = _fixture(path, [json.dumps({"questions": questions})])
    start = await handler.handle(
        {
            "initial_context": goal,
            "cwd": str(path),
            "structured_first_batch": True,
            "batch_page_size": capacity,
        }
    )
    meta = start.value.meta
    sid = meta["session_id"]
    pages = meta["question_pages"]
    assert [q["question_id"] for page in pages for q in page] == [
        q["question_id"] for q in meta["questions"]
    ]
    response = await handler.handle(
        {
            "session_id": sid,
            "batch_page_size": capacity,
            "batch_confirm_digest": meta["batch_digest"],
            "batch_independence_confirmed": True,
            "batch_answers_text": " / ".join(f"{i}: {label}" for i, label in enumerate(labels, 1)),
        }
    )
    assert response.value.meta["batch_complete"]
    adapter.complete.assert_awaited_once()
    state = (await engine.load_state(sid)).value
    assert [r.question_id for r in state.rounds] == [q["question_id"] for q in meta["questions"]]
    return state, len(pages)


async def _extract(messages, _config):
    """Use actual projected answers as constraints. Only Yes adds an optional column."""
    constraints = []
    for line in messages[-1].content.splitlines():
        if line.startswith("Initial Context: "):
            goal = line.removeprefix("Initial Context: ")
        elif line.startswith("Q: "):
            question = line[3:]
        elif line.startswith("A: "):
            answer = line[3:].removeprefix("[from-user] ")
            if question in _BINARY:
                assert answer in ("Yes", "No")
                if answer == "Yes":
                    constraints.append(_BINARY[question])
            elif question == _MULTI:
                constraints.extend(json.loads(answer.removeprefix("Selected options (JSON): ")))
            else:
                constraints.append(answer)
    content = f"""GOAL: {goal}
CONSTRAINTS: {json.dumps(constraints)}
ACCEPTANCE_CRITERIA: [{{"description":"An order can be exported","verify":"NONE","artifacts":"NONE","expect":"NONE"}}]
ONTOLOGY_NAME: Order
ONTOLOGY_DESCRIPTION: Exported order"""
    return Result.ok(SimpleNamespace(content=content))


@pytest.mark.parametrize(
    "goal,labels,selected,privacy",
    [
        pytest.param("I want a CSV export.", "-", (), "Exclude PII", id="vague-idea"),
        pytest.param(
            "Our CSV exporter is slow.",
            "b",
            ("Item count",),
            "Omit names, addresses",
            id="maintainer",
        ),
        pytest.param(
            "Help me get my first CSV.",
            "a,c",
            ("Order ID", "Order total"),
            "개인정보 제외 / 2: 이름, 주소",
            id="onboarding",
        ),
    ],
)
async def test_same_seed_across_question_formats(tmp_path, goal, labels, selected, privacy):
    yes_no = ["Yes" if field in selected else "No" for field in _COLUMNS]
    extractor = SimpleNamespace(complete=AsyncMock(side_effect=_extract))
    generator = SeedGenerator(llm_adapter=extractor, output_dir=tmp_path, model="synthetic")
    score = AmbiguityScorer(llm_adapter=extractor, model="synthetic").parse_score_response(
        '{"goal_clarity_score":0.9,"constraint_clarity_score":0.9,"success_criteria_clarity_score":0.9}'
    )
    seeds = []
    presentations = {}
    for multi in (False, True):
        questions = _questions(multi)
        answers = [labels] if multi else yes_no
        choices = [labels] if multi else ["a" if a == "Yes" else "b" for a in yes_no]
        for batch in (False, True):
            path = tmp_path / f"multi-{multi}-batch-{batch}"
            if batch:
                state, count = await _batch(
                    path, goal, questions, [*choices, "b", json.dumps(privacy)]
                )
            else:
                state, count = await _one_at_a_time(
                    path, goal, questions, [*answers, "Offline", privacy]
                )
            presentations[multi, batch] = count
            assert [r.question for r in state.rounds] == [
                q["presentation"]["question"] for q in questions
            ]
            assert state.rounds[-1].user_response == privacy
            if multi:
                context = generator._build_interview_context(state)
                for absent in set(_COLUMNS) - set(selected):
                    assert absent not in context
            seed = (await generator.generate(state, score)).value
            assert seed.goal == goal
            assert seed.constraints == (*selected, "Offline", privacy)
            seeds.append(seed.model_dump(exclude={"metadata"}))
    assert presentations == {(False, False): 5, (False, True): 1, (True, False): 3, (True, True): 1}
    assert all(seed == seeds[0] for seed in seeds)


async def test_paged_batch_preserves_explicit_selection_order(tmp_path):
    state, pages = await _batch(
        tmp_path,
        "Export orders to CSV",
        _questions(True),
        ["c,a", "b", '"Exclude PII"'],
        capacity=2,
    )
    assert pages == 2
    assert state.rounds[0].batch_selected_indices == (3, 1)
    assert state.rounds[0].user_response == (
        '[from-user] Selected options (JSON): ["Order total", "Order ID"]'
    )
    assert state.rounds[2].user_response == "Exclude PII"


async def test_dependent_proposal_resumes_as_one_question(tmp_path):
    questions = _questions(True)
    questions[-1]["depends_on"] = ["first"]
    engine, handler, adapter = _fixture(tmp_path, [json.dumps({"questions": questions}), _RUNTIME])
    start = await handler.handle(
        {
            "initial_context": "Export orders to CSV",
            "cwd": str(tmp_path),
            "structured_first_batch": True,
        }
    )
    assert start.value.is_error and start.value.meta["recoverable"]
    sid = start.value.meta["session_id"]
    resumed = await handler.handle({"session_id": sid})
    assert not resumed.value.is_error and resumed.value.meta["session_id"] == sid
    state = (await engine.load_state(sid)).value
    assert [(r.question, r.batch_id, r.user_response) for r in state.rounds] == [
        (_RUNTIME, None, None)
    ]
    assert adapter.complete.await_count == 2
