"""Real SDK client, synthetic Python peer, real SDK in-process MCP server."""

import asyncio
from pathlib import Path
import sys

from claude_agent_sdk import ClaudeAgentOptions, ClaudeSDKClient, create_sdk_mcp_server, tool

HOME = Path.home()


@tool("echo", "Local cancellation probe", {"value": str})
async def echo(args):
    if args["value"] == "wait":
        (HOME / "entered").touch()
        try:
            await asyncio.Event().wait()
        except asyncio.CancelledError:
            (HOME / "cancelled").touch()
            raise
    return {"content": [{"type": "text", "text": "echo:" + args["value"]}]}


async def main():
    seen = set()

    def observe(frame, event, arg):
        if event == "call" and frame.f_code.co_filename.endswith("/_mcp_compat.py"):
            seen.add(frame.f_code.co_name)

    sys.setprofile(observe)
    try:
        server = create_sdk_mcp_server(name="probe", tools=[echo])
        options = ClaudeAgentOptions(
            cli_path=HOME / "peer", mcp_servers={"probe": server}, stderr=print
        )
        async with asyncio.timeout(15):
            async with ClaudeSDKClient(options=options):
                while not (HOME / "passed").exists():
                    await asyncio.sleep(0.02)
    finally:
        sys.setprofile(None)
    assert (HOME / "cancelled").exists() and (HOME / "eof").exists()
    assert {"build_tool_server", "parse_jsonrpc", "dump_jsonrpc"} <= seen, seen
    print("bridge", sorted(seen), "cancel", (HOME / "passed").read_text(), "EOF")


asyncio.run(main())
