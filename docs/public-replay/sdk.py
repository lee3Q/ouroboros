import asyncio
import sys

import claude_agent_sdk as sdk

from ouroboros.providers.base import CompletionConfig, Message, MessageRole
from ouroboros.providers.claude_code_adapter import ClaudeCodeAdapter

attempts = iter([("Retry as JSON", 10, 4, 0.125), ('{"ok":true}', 2, 1, 0.25)])


async def fixed(*, prompt, options):
    text, inputs, outputs, cost = next(attempts)
    yield sdk.ResultMessage(
        subtype="success",
        duration_ms=1,
        duration_api_ms=1,
        is_error=False,
        num_turns=1,
        session_id="offline",
        result=text,
        usage={"input_tokens": inputs, "output_tokens": outputs},
        total_cost_usd=cost,
    )


sdk.query = fixed
response = asyncio.run(
    ClaudeCodeAdapter().complete(
        [Message(role=MessageRole.USER, content="Return JSON")],
        CompletionConfig(model="claude-sonnet-4-6", response_format={"type": "json_object"}),
    )
).value
assert response.content == '{"ok":true}' and next(attempts, None) is None
usage = response.usage
actual = (
    usage.prompt_tokens,
    usage.completion_tokens,
    usage.total_tokens,
    response.raw_response.get("total_cost_usd"),
)
assert actual == {"main": (0, 0, 0, None), "pr": (12, 5, 17, 0.375)}[sys.argv[1]], actual
print("SDK retry (input, output, total, synthetic cost)", actual)
