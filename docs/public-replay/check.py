import asyncio
import json
from pathlib import Path

import jsonschema
from mcp import Client, StdioServerParameters
import yaml

from ouroboros.bigbang.seed_generator import load_seed, save_seed_sync
from ouroboros.core.seed import Seed


async def main():
    params = StdioServerParameters(
        command="/bin/bash",
        env={"OUROBOROS_TELEMETRY": "0"},
        args=[
            "-c",
            "set -o pipefail; ouroboros mcp serve --runtime claude-cli --llm-backend claude_code | tee wire",
        ],
    )
    async with Client(params) as client:
        tools = {
            t.name: t.model_dump(by_alias=True)["inputSchema"]
            for t in (await client.list_tools()).tools
        }

        async def call(name, expected_error=False, **kw):
            name = "ouroboros_" + name
            jsonschema.validate(kw, tools[name])
            r = await client.call_tool(name, kw)
            s = r.content[0].text
            assert bool(r.model_dump(by_alias=True).get("isError")) == expected_error, s[:400]
            return s

        sid = "interview_0123456789abcdef"
        await call(
            "interview",
            initial_context="Build a new offline CLI to count lines from UTF-8 standard input.",
            interview_id=sid,
            cwd=str(Path.cwd()),
        )
        await call(
            "interview",
            session_id=sid,
            answer="Count LF only. Two LF lines print 2. Empty input prints 0.",
        )
        early = await call("generate_seed", expected_error=True, session_id=sid)
        assert "0.21 exceeds threshold" in early, early
        for a in ["Read UTF-8 stdin.", "No network.", "Ignore unterminated lines."]:
            if "Interview completed." in await call("interview", session_id=sid, answer=a):
                break
        else:
            raise AssertionError("Interview did not close")
        s = await call("generate_seed", session_id=sid)
        assert "Client Gate Warning" in s
        seed = Seed.from_dict(yaml.safe_load(s.split("--- Seed YAML ---")[1]))
        assert (
            seed.metadata.interview_id == sid
            and seed.goal == "Count lines from standard input offline"
        )
        assert abs(seed.metadata.ambiguity_score - 0.03) < 1e-8
        path = Path("saved.yaml")
        assert save_seed_sync(seed, path).is_ok
        assert (await load_seed(path)).value == seed
    frames = Path("wire").read_bytes().splitlines()
    assert len(frames) >= 9
    for line in frames:
        assert json.loads(line)["jsonrpc"] == "2.0"
    trace = Path("trace").read_text().splitlines()
    assert {"question", "turn", "score", "extract"} <= set(trace), trace
    print("PASS stdio, early rejection 0.21, closure 0.03, Seed round trip", trace)


asyncio.run(main())
