"""Use installed SDK types while replacing the paid query boundary."""

import asyncio

import pytest

from ouroboros.providers.base import CompletionConfig, Message, MessageRole, UsageInfo
from ouroboros.providers.claude_code_adapter import ClaudeCodeAdapter

sdk = pytest.importorskip("claude_agent_sdk")


@pytest.mark.asyncio
async def test_installed_sdk_options_and_result_preserve_completion(monkeypatch) -> None:
    captured = []

    async def query(*, prompt, options):
        captured.append((prompt, options))
        yield sdk.SystemMessage(subtype="init", data={"session_id": "synthetic-session"})
        yield sdk.ResultMessage(
            subtype="success",
            duration_ms=1,
            duration_api_ms=1,
            is_error=False,
            num_turns=1,
            session_id="synthetic-session",
            total_cost_usd=0.0,
            result="synthetic response",
            usage={"input_tokens": 3, "output_tokens": 5},
        )

    monkeypatch.setattr(sdk, "query", query)
    adapter = ClaudeCodeAdapter()
    result = await adapter.complete(
        [
            Message(role=MessageRole.SYSTEM, content="synthetic instruction"),
            Message(role=MessageRole.USER, content="synthetic input"),
        ],
        CompletionConfig(model="claude-sonnet-5-5", max_tokens=32),
    )

    assert result.is_ok, result.error if result.is_err else None
    assert result.value.content == "synthetic response"
    assert result.value.raw_response["session_id"] == "synthetic-session"
    assert result.value.usage == UsageInfo(3, 5, 8)
    assert result.value.raw_response["total_cost_usd"] == 0.0
    assert len(captured) == 1
    prompt, options = captured[0]
    assert isinstance(options, sdk.ClaudeAgentOptions)
    assert options.model == "claude-sonnet-5-5"
    assert options.system_prompt == "synthetic instruction"
    assert "synthetic input" in prompt
    assert "synthetic instruction" not in prompt


CACHE = {
    "input_tokens": 10,
    "output_tokens": 4,
    "cache_read_input_tokens": 100,
    "cache_creation_input_tokens": 20,
    "cache_creation": {"ephemeral_5m_input_tokens": 20},
}
ZERO = {"input_tokens": 0, "output_tokens": 0}


def terminal(usage=CACHE, cost=0.125, text="What should be saved?", subtype="success"):
    return sdk.ResultMessage(
        subtype=subtype,
        duration_ms=1,
        duration_api_ms=1,
        is_error=subtype != "success",
        num_turns=1,
        session_id="offline",
        usage=usage,
        total_cost_usd=cost,
        result=text,
    )


async def complete(monkeypatch, *streams, structured=False):
    attempts = iter(streams)

    async def query(**kwargs):
        for message in next(attempts):
            if isinstance(message, BaseException):
                raise message
            yield message

    monkeypatch.setattr(sdk, "query", query)
    result = await ClaudeCodeAdapter().complete(
        [Message(role=MessageRole.USER, content="Interview me")],
        CompletionConfig(
            model="claude-sonnet-4-6",
            response_format={"type": "json_object"} if structured else None,
        ),
    )
    assert next(attempts, None) is None
    return result


@pytest.mark.parametrize("partial", [False, True])
async def test_terminal_authority(monkeypatch, partial):
    last = terminal(subtype="error_max_turns" if partial else "success")
    result = await complete(
        monkeypatch,
        [
            sdk.AssistantMessage([sdk.TextBlock("What should be saved?")], "offline", usage=CACHE),
            sdk.SystemMessage("compact_boundary", {"pre_tokens": 200}),
            last,
            last,
        ],
    )
    assert result.value.finish_reason == ("length" if partial else "stop")
    assert result.value.usage == UsageInfo(10, 4, 14, 120)
    assert result.value.raw_response["total_cost_usd"] == 0.125


@pytest.mark.parametrize("usage,cost", [(None, None), (ZERO, 0.0), ({"total_tokens": 134}, None)])
async def test_zero_absent_and_total_only(monkeypatch, usage, cost):
    response = (await complete(monkeypatch, [terminal(usage, cost)])).value
    assert response.usage == UsageInfo(0, 0, 0, 134 if usage and "total_tokens" in usage else 0)
    assert (response.raw_response.get("usage") is None) == (usage is None)
    assert response.raw_response.get("total_cost_usd") == cost


@pytest.mark.parametrize("known", [True, False])
async def test_retry_after_prose(monkeypatch, known):
    first = terminal() if known else terminal(None, None)
    response = (
        await complete(
            monkeypatch,
            [first],
            [terminal({"input_tokens": 2, "output_tokens": 1}, 0.25, '{"ok":true}')],
            structured=True,
        )
    ).value
    assert response.content == '{"ok":true}'
    assert response.usage == (UsageInfo(12, 5, 17, 120) if known else UsageInfo(0, 0, 0))
    assert response.raw_response.get("total_cost_usd") == (0.375 if known else None)
    assert (response.raw_response.get("usage") is not None) == known


async def test_transient_error_and_retry(monkeypatch):
    result = await complete(
        monkeypatch,
        [terminal(text="overloaded", subtype="error_during_execution")],
        [terminal(ZERO, 0.0)],
    )
    assert result.value.usage == UsageInfo(10, 4, 14, 120)
    assert result.value.raw_response["total_cost_usd"] == 0.125


async def test_cancel_during_stream(monkeypatch):
    with pytest.raises(asyncio.CancelledError):
        await complete(
            monkeypatch,
            [
                sdk.AssistantMessage([sdk.TextBlock("Partial")], "offline", usage=CACHE),
                asyncio.CancelledError(),
            ],
        )


async def test_failure_after_terminal(monkeypatch):
    result = await complete(monkeypatch, [terminal(), ValueError("offline stream failed")])
    assert result.is_err
    assert result.error.details["usage"]["total_tokens"] == 134
    assert result.error.details["total_cost_usd"] == 0.125


@pytest.mark.parametrize("bad_cost", [None, -1, True, float("inf"), float("nan"), 10**400])
async def test_unknown_cost_keeps_reported_tokens(monkeypatch, bad_cost):
    response = (
        await complete(
            monkeypatch,
            [terminal(cost=bad_cost)],
            [terminal(ZERO, 0.25, '{"ok":true}')],
            structured=True,
        )
    ).value
    assert response.usage == UsageInfo(10, 4, 14, 120)
    assert response.raw_response["total_cost_usd"] is None


@pytest.mark.parametrize(
    "bad_usage",
    [None, {3: 1}, {**CACHE, "cache_read_input_tokens": -1}, {**CACHE, "total_tokens": 14}],
)
async def test_unknown_tokens_keep_reported_cost(monkeypatch, bad_usage):
    response = (
        await complete(
            monkeypatch,
            [terminal(bad_usage)],
            [terminal(CACHE, 0.25, '{"ok":true}')],
            structured=True,
        )
    ).value
    assert response.usage == UsageInfo(0, 0, 0)
    assert response.raw_response["usage"] is None
    assert response.raw_response["total_cost_usd"] == 0.375
