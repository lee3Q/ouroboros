"""Real Ouroboros client -> installed stdio server -> local event store."""

import asyncio
import os
import sys

from ouroboros.mcp.client.adapter import MCPClientAdapter
from ouroboros.mcp.types import MCPServerConfig, TransportType


async def main():
    config = MCPServerConfig(
        name="local",
        transport=TransportType.STDIO,
        command=os.environ["PROBE_SERVER"],
        args=("mcp", "serve", *sys.argv[1:]),
        env=dict(os.environ),
    )
    async with MCPClientAdapter(max_retries=1) as client:
        connected = await client.connect(config)
        assert connected.is_ok, connected.error
        tools = await client.list_tools()
        assert tools.is_ok and any(t.name == "ouroboros_query_events" for t in tools.value)
        result = await client.call_tool("ouroboros_query_events", {"session_id": "offline"})
        assert result.is_ok, result.error
        assert not result.value.is_error and result.value.content, result.value
        print("events", result.value.content[0].text)
    assert not client.is_connected
    print("disconnected")


asyncio.run(main())
