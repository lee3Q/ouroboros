"""Offline query transcripts for the one-shot Claude adapter.

Only query is replaced. Decode public synthetic wire frames with the pinned SDK.
Expected totals are fixed independently of the provider's normalization helpers.
"""

import pytest

from ouroboros.providers.base import CompletionConfig, Message, MessageRole, UsageInfo
from ouroboros.providers.claude_code_adapter import ClaudeCodeAdapter

sdk = pytest.importorskip("claude_agent_sdk")
parser = pytest.importorskip("claude_agent_sdk._internal.message_parser")

MODEL = "claude-sonnet-5-5"
A = {
    "input_tokens": 100,
    "output_tokens": 20,
    "cache_read_input_tokens": 30,
    "cache_creation_input_tokens": 40,
}
B = {
    "input_tokens": 200,
    "output_tokens": 40,
    "cache_read_input_tokens": 60,
    "cache_creation_input_tokens": 80,
}
ZERO = {
    "input_tokens": 0,
    "output_tokens": 0,
    "cache_read_input_tokens": 0,
    "cache_creation_input_tokens": 0,
}
BREAKDOWN = {
    MODEL: {
        "inputTokens": 100,
        "outputTokens": 20,
        "cacheReadInputTokens": 30,
        "cacheCreationInputTokens": 40,
        "webSearchRequests": 0,
        "costUSD": 0.125,
        "contextWindow": 200000,
        "maxOutputTokens": 32000,
    }
}
ONE = ({**A, "total_tokens": 190}, 0.125)
BOTH = (
    {
        "input_tokens": 300,
        "output_tokens": 60,
        "cache_read_input_tokens": 90,
        "cache_creation_input_tokens": 120,
        "total_tokens": 570,
    },
    0.5,
)


def terminal(**fields):
    return {
        "type": "result",
        "subtype": "success",
        "duration_ms": 20,
        "duration_api_ms": 12,
        "is_error": False,
        "num_turns": 1,
        "session_id": "first",
        "result": "summary",
        "usage": A,
        "total_cost_usd": 0.125,
        **fields,
    }


def assistant():
    return {
        "type": "assistant",
        "session_id": "first",
        "message": {
            "model": MODEL,
            "content": [{"type": "text", "text": "Draft findings."}],
            "usage": A,
        },
    }


@pytest.fixture
def replay(monkeypatch):
    pending = []
    observed = []

    async def query(*, prompt, options):
        observed.append((prompt, options))
        for frame in pending.pop(0):
            if isinstance(frame, Exception):
                raise frame
            message = parser.parse_message(frame)
            assert isinstance(message, (sdk.AssistantMessage, sdk.ResultMessage))
            if "modelUsage" in frame:
                assert message.model_usage == frame["modelUsage"]
            yield message

    monkeypatch.setattr(sdk, "query", query)
    adapter = ClaudeCodeAdapter()

    async def run(*attempts, json=False):
        pending.extend(attempts)
        observed.clear()
        result = await adapter.complete(
            [Message(role=MessageRole.USER, content="Summarize the findings.")],
            CompletionConfig(
                model=MODEL, response_format={"type": "json_object"} if json else None
            ),
        )
        assert len(observed) == len(attempts) and not pending
        for prompt, options in observed:
            assert isinstance(prompt, str) and "Summarize the findings." in prompt
            assert isinstance(options, sdk.ClaudeAgentOptions)
            assert options.resume is None and not options.continue_conversation
        return result

    return run


def report(result):
    data = result.error.details if result.is_err else result.value.raw_response
    return data.get("usage"), data.get("total_cost_usd")


async def test_running_snapshot_and_replayed_terminal(replay):
    latest = terminal(num_turns=2, usage=B, total_cost_usd=0.375)
    result = await replay([assistant(), terminal(modelUsage=BREAKDOWN), latest, latest.copy()])
    assert result.is_ok
    assert report(result) == ({**B, "total_tokens": 380}, 0.375)
    assert result.value.usage == UsageInfo(200, 40, 240, 140)


async def test_identical_calls_are_independent_even_without_uuid(replay):
    frame = terminal(modelUsage=BREAKDOWN)
    first = await replay([frame])
    unknown = await replay([terminal(usage=None, total_cost_usd=None, modelUsage=BREAKDOWN)])
    second = await replay([frame.copy()])
    assert first.is_ok and unknown.is_ok and second.is_ok
    assert [report(r) for r in (first, unknown, second)] == [ONE, (None, None), ONE]
    assert first.value.usage == second.value.usage == UsageInfo(100, 20, 120, 70)


@pytest.mark.parametrize("stop", ["max_tokens", "tool_use"])
async def test_partial_and_rejected_partial_keep_the_same_report(replay, stop):
    frame = terminal(
        is_error=True,
        result=None,
        subtype="error_max_turns",
        stop_reason=stop,
        terminal_reason="max_turns",
        modelUsage=BREAKDOWN,
    )
    result = await replay([assistant(), frame])
    if stop == "tool_use":
        assert result.is_err and result.error.details["partial_rejected"]
    else:
        assert result.is_ok and result.value.finish_reason == "length"
        assert result.value.content == "Draft findings."
    assert report(result) == ONE


@pytest.mark.parametrize(
    ("usage", "cost", "expected"),
    [
        (B, 0.375, BOTH),
        (None, 0.375, (None, 0.5)),
        (B, None, (BOTH[0], None)),
        (None, None, (None, None)),
        (ZERO, 0.0, ONE),
    ],
)
async def test_retry_ending_in_structured_error(replay, usage, cost, expected):
    frame = terminal(
        session_id="second",
        is_error=True,
        api_error_status=400,
        terminal_reason="api_error",
        result="API Error: invalid request",
        usage=usage,
        total_cost_usd=cost,
    )
    trailing = sdk.ResultError(
        "Claude Code returned an error result: API Error: invalid request", data=frame, exit_code=1
    )
    result = await replay([terminal()], [frame, trailing], json=True)
    assert result.is_err and result.error.status_code == 400
    assert result.error.details["error_type"] == "ClaudeResultError"
    assert report(result) == expected


@pytest.mark.parametrize("after", [False, True])
async def test_process_exit_during_second_attempt(replay, after):
    frames = [terminal(session_id="second", usage=B, total_cost_usd=0.375)] if after else []
    result = await replay(
        [terminal()], [*frames, sdk.ProcessError("closed", exit_code=2)], json=True
    )
    assert result.is_err and result.error.details["error_type"] == "ProcessError"
    assert report(result) == (BOTH if after else (None, None))


async def test_zero_after_repeated_prose_is_still_known(replay):
    frame = terminal(usage=ZERO, total_cost_usd=0.0)
    result = await replay(*[[dict(frame, session_id=str(i))] for i in range(4)], json=True)
    assert result.is_err and "JSON format required" in result.error.message
    assert report(result) == ({**ZERO, "total_tokens": 0}, 0.0)


async def test_identical_spend_across_transient_attempts(replay):
    failed = terminal(
        is_error=True,
        api_error_status=529,
        terminal_reason="api_error",
        result="API Error: overloaded",
    )
    result = await replay([failed], [terminal(session_id="second")])
    assert result.is_ok and result.value.content == "summary"
    assert report(result) == ({**B, "total_tokens": 380}, 0.25)
    assert result.value.usage == UsageInfo(200, 40, 240, 140)


async def test_assistant_only_exit_has_no_terminal_authority(replay):
    result = await replay([assistant(), sdk.ProcessError("closed", exit_code=2)])
    assert result.is_err and result.error.details["error_type"] == "ProcessError"
    assert report(result) == (None, None)


async def test_cache_ttl_breakdown_is_inclusive(replay):
    usage = {
        **A,
        "cache_creation": {"ephemeral_5m_input_tokens": 11, "ephemeral_1h_input_tokens": 29},
    }
    result = await replay([terminal(usage=usage, modelUsage=BREAKDOWN)])
    assert result.is_ok and result.value.content == "summary"
    assert report(result) == ONE
    assert result.value.usage == UsageInfo(100, 20, 120, 70)


async def test_partial_followed_by_nonzero_exit_preserves_terminal_spend(replay):
    frame = terminal(
        is_error=True,
        result=None,
        subtype="error_max_turns",
        stop_reason="max_tokens",
        terminal_reason="max_turns",
        errors=["Maximum turns reached"],
    )
    trailing = sdk.ResultError(
        "Claude Code returned an error result: Maximum turns reached", data=frame, exit_code=1
    )
    result = await replay([assistant(), frame, trailing])
    # The exit currently changes the response path. Only accounting is under test.
    print(
        "Max-turn exit outcome",
        result.error.details["error_type"] if result.is_err else result.value.finish_reason,
    )
    assert report(result) == ONE


async def test_json_recovery_with_missing_cost_keeps_token_split(replay):
    recovered = terminal(session_id="second", result='{"ok":true}', usage=B, total_cost_usd=None)
    result = await replay([terminal()], [recovered], json=True)
    assert result.is_ok and result.value.content == '{"ok":true}'
    assert report(result) == (BOTH[0], None)
    assert result.value.usage == UsageInfo(300, 60, 360, 210)
