"""Default MCP interview handler binding positional answers to an issued display."""

from contextvars import ContextVar
from dataclasses import dataclass, replace
from hashlib import sha256
import json
from pathlib import Path
from typing import Any

from ouroboros.bigbang.interview import InterviewEngine, InterviewState
from ouroboros.core.errors import ValidationError
from ouroboros.core.types import Result
from ouroboros.mcp.errors import MCPServerError, MCPToolError
from ouroboros.mcp.tools.authoring_handlers import InterviewHandler as BaseInterviewHandler
from ouroboros.mcp.types import MCPToolDefinition, MCPToolParameter, MCPToolResult, ToolInputType

_FIELD = "first_question_revision"
_SELECTIONS = ("selected_first_choice", "selected_first_choices", "selected_first_choices_text")
_RECONFIRM = (
    "Missing or changed first question revision. Resume with session_id, show the current "
    "question and choices, and ask the person to select again. Never retry old positions."
)


def choice_revision(state: InterviewState) -> str | None:
    """Hash the ordered display as well as its version, including legacy unversioned edits."""
    if not state.rounds:
        return None
    pending = state.rounds[-1]
    presentation = pending.first_question_presentation
    if pending.user_response is not None or presentation is None or pending.batch_id:
        return None
    identity = [
        "first-question-v1",
        state.interview_id,
        state.persistence_revision,
        state.requirement_input_revision,
        pending.round_number,
        pending.question_id,
        pending.timestamp.isoformat(),
        pending.question,
        presentation.model_dump(mode="json"),
    ]
    return sha256(json.dumps(identity, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


@dataclass
class _Turn:
    expected: str | None
    issued: str | None = None


# The parent creates a fresh engine per call. Keep simultaneous calls on the
# same handler isolated, including calibration and resume.
_turn: ContextVar[_Turn] = ContextVar("first_question_turn")


class _ChoiceEngine(InterviewEngine):
    async def load_state(self, interview_id: str) -> Result[InterviewState, ValidationError]:
        loaded = await super().load_state(interview_id)
        if loaded.is_ok:
            turn = _turn.get()
            turn.issued = choice_revision(loaded.value)
            if turn.expected is not None and (
                loaded.value.interview_id != interview_id or turn.expected != turn.issued
            ):
                return Result.err(ValidationError(_RECONFIRM, field=_FIELD))
        return loaded

    async def save_state(self, state: InterviewState) -> Result[Path, ValidationError]:
        saved = await super().save_state(state)
        if saved.is_ok:
            _turn.get().issued = choice_revision(state)
        elif _turn.get().expected is not None:
            return Result.err(
                ValidationError(
                    f"{saved.error}. Reload to check whether the answer was saved. "
                    "If still pending, redisplay and ask the person to select again.",
                    field=_FIELD,
                )
            )
        return saved


class InterviewHandler(BaseInterviewHandler):
    """Keep the registered producer name and constructor while guarding selections."""

    @property
    def definition(self) -> MCPToolDefinition:
        base = super().definition
        revision = MCPToolParameter(
            name=_FIELD,
            type=ToolInputType.STRING,
            required=False,
            description=(
                "Required with selected_first_choice, selected_first_choices or "
                "selected_first_choices_text. Echo first_question_revision from the exact "
                "display the person answered. On mismatch redisplay and ask again."
            ),
        )
        return replace(base, parameters=(*base.parameters, revision))

    def _create_interview_engine(self) -> tuple[InterviewEngine, Any]:
        engine, adapter = super()._create_interview_engine()
        if type(engine) is not InterviewEngine:
            raise TypeError("Choice revisions require the file-backed InterviewEngine")
        return _ChoiceEngine(
            llm_adapter=adapter,
            state_dir=engine.state_dir,
            model=engine.model,
            temperature=engine.temperature,
            max_tokens=engine.max_tokens,
            suppress_tool_use_prompt_cues=engine.suppress_tool_use_prompt_cues,
        ), adapter

    async def handle(self, arguments: dict[str, Any]) -> Result[MCPToolResult, MCPServerError]:
        arguments = dict(arguments)
        selecting = any(arguments.get(key) is not None for key in _SELECTIONS)
        expected = arguments.get(_FIELD)
        if selecting and (not isinstance(expected, str) or not expected):
            return Result.err(MCPToolError(_RECONFIRM, tool_name="ouroboros_interview"))
        turn = _Turn(expected if selecting else None)
        token = _turn.set(turn)
        try:
            result = await super().handle(arguments)
            if result.is_ok and turn.issued and "first_question_presentation" in result.value.meta:
                result.value.meta[_FIELD] = turn.issued
            return result
        finally:
            _turn.reset(token)


# Preserve the original opt-in import for explicitly composed servers.
ChoiceRevisionHandler = InterviewHandler
