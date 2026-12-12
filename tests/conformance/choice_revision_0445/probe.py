"""Run the same selection through independent display, edit and answer processes."""

import asyncio
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

SID = "interview_20260116_120000"
KEY = "first_question_revision"
PRESENTATION = "first_question_presentation"
FILE = Path(f"interview_{SID}.json")


class Transport:
    async def complete(self, messages, config):
        from ouroboros.core.types import Result

        with Path("calls").open("a") as log:
            log.write("Q")
        return Result.ok(SimpleNamespace(content="Which channel?"))


async def worker(action, multi):
    from ouroboros.bigbang.interview import InterviewEngine, InterviewRound, InterviewState

    if sys.argv[1].startswith("before-"):
        from ouroboros.mcp.tools.authoring_handlers import InterviewHandler

        action = action.removeprefix("before-")
    else:
        from ouroboros.mcp.tools.choice_revision_handler import (
            ChoiceRevisionHandler as InterviewHandler,
        )

    transport = Transport()
    engine = InterviewEngine(llm_adapter=transport, state_dir=Path.cwd(), model="synthetic")
    handler = InterviewHandler(interview_engine=engine, llm_adapter=transport, data_dir=Path.cwd())
    try:
        if action == "create":
            question = "Which columns to export?"
            pending = InterviewRound(
                round_number=1,
                question=question,
                first_question_presentation={
                    "question": question,
                    "choices": ["Name", "Email", "City"],
                    "multi_select": multi,
                    "direct_input_label": "Other",
                },
            )
            state = InterviewState(
                interview_id=SID, initial_context="Export a roster", rounds=[pending]
            )
            assert (await engine.save_state(state)).is_ok
        elif action == "swap":
            state = (await engine.load_state(SID)).value
            previous = state.persistence_revision
            data = state.rounds[0].model_dump(mode="json")
            data[PRESENTATION]["choices"] = ["Name", "City", "Email"]
            state.rounds[0] = InterviewRound.model_validate(data)
            assert (await engine.save_state(state)).is_ok
            assert state.persistence_revision != previous
            return
        elif action == "answer":
            payload = json.loads(Path("selection.json").read_text())
            result = await handler.handle(payload)
            saved = (await engine.load_state(SID)).value.rounds[0]
            Path("outcome").write_text(
                json.dumps(
                    [result.is_ok, saved.user_response, saved.first_question_selected_indices]
                )
            )
            return
        shown = (await handler.handle({"session_id": SID})).value.meta
        choices = shown[PRESENTATION]["choices"]
        position = 2 if action == "create" else 3
        assert choices[position - 1] == "Email"
        args = (
            {"selected_first_choices": [position, 1]}
            if multi
            else {"selected_first_choice": position}
        )
        if KEY in shown:
            args[KEY] = shown[KEY]
        Path("selection.json").write_text(json.dumps({"session_id": SID, **args}))
    finally:
        await handler.close()


def replay(root, multi, before):
    def run(action):
        subprocess.run(
            [
                sys.executable,
                Path(__file__).resolve(),
                ("before-" if before else "") + action,
                str(int(multi)),
            ],
            cwd=root,
            check=True,
            stdout=subprocess.DEVNULL,
            timeout=30,
        )

    run("create")
    run("swap")
    original = (root / FILE).read_bytes()
    run("answer")
    outcome = json.loads((root / "outcome").read_text())
    print("multi" if multi else "single", "old", outcome, flush=True)
    calls = root / "calls"
    if before:
        assert outcome == [
            True,
            '[from-user] Selected options (JSON): ["City", "Name"]'
            if multi
            else "[from-user] City",
            [2, 1] if multi else None,
        ]
    else:
        assert outcome == [False, None, None] and not calls.exists()
        assert (root / FILE).read_bytes() == original
        run("redisplay")
        assert (root / FILE).read_bytes() == original
        run("answer")
        outcome = json.loads((root / "outcome").read_text())
        print("renewed", outcome, flush=True)
        assert outcome == [
            True,
            '[from-user] Selected options (JSON): ["Email", "Name"]'
            if multi
            else "[from-user] Email",
            [3, 1] if multi else None,
        ]
    assert calls.read_text() == "Q"


if __name__ == "__main__":
    if len(sys.argv) == 3:
        asyncio.run(worker(sys.argv[1], bool(int(sys.argv[2]))))
    else:
        for multiple in (False, True):
            with tempfile.TemporaryDirectory() as directory:
                replay(Path(directory), multiple, sys.argv[1:] == ["--before"])
