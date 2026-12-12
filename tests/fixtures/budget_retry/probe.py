"""Offline cross-revision interview probe. See adjacent README for isolated execution."""

import asyncio
import math
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

BLOCKED = []


def offline(event, args):
    if event in {
        "subprocess.Popen",
        "os.system",
        "os.exec",
        "os.posix_spawn",
        "socket.connect",
        "socket.getaddrinfo",
        "socket.sendto",
        "socket.sendmsg",
    }:
        BLOCKED.append(event)
        raise PermissionError(event)


async def probe(root, revision):
    import claude_agent_sdk as sdk

    from ouroboros.bigbang.interview import InterviewEngine
    from ouroboros.core.errors import ProviderError
    from ouroboros.providers.claude_code_adapter import ClaudeCodeAdapter

    def terminal(cost, error=False):
        return sdk.ResultMessage(
            subtype="error_during_execution" if error else "success",
            duration_ms=1,
            duration_api_ms=1,
            is_error=error,
            num_turns=1,
            session_id="offline",
            usage={"input_tokens": 3, "output_tokens": 1},
            total_cost_usd=cost,
            result="overloaded" if error else "Which file?",
        )

    first = terminal(0.0625, error=True)
    pause = asyncio.Event()
    waiting = object()
    streams = [
        [first, first],
        [terminal(0.0625)],
        [terminal(0.125), ValueError("stream interrupted")],
        [terminal(0.0)],
        [terminal(None)],
        [terminal(0.0625)],
        [terminal(0.5), waiting],
        [terminal(0.0)],
    ]
    attempts = []

    async def query(**kwargs):
        attempts.append(len(attempts))
        for frame in streams[attempts[-1]]:
            if frame is waiting:
                pause.set()
                await asyncio.Event().wait()
            if isinstance(frame, Exception):
                raise frame
            yield frame

    engine = InterviewEngine(ClaudeCodeAdapter(), root, model="claude-sonnet-4-6")
    state = (await engine.start_interview("Export invoices to CSV")).unwrap()
    ledger = getattr(state, "usage_ledger", None)
    assert (ledger is not None) == (revision == "56031c30")

    async def ask():
        return await engine.ask_next_question(state)

    with patch.object(sdk, "query", query):
        assert (await ask()).unwrap() == "Which file?"
        assert len(attempts) == 2
        if ledger is not None:
            (event,) = ledger.events
            assert event.total_cost_usd == ledger.known_cost_usd == 0.125
            assert event.usage["total_tokens"] == 8
            ledger.record(event)
            assert ledger.events == (event,)

        failed = await ask()
        assert failed.is_err and isinstance(failed.error, ProviderError)
        details = failed.error.details
        if revision == "0a73acfb":
            assert "total_cost_usd" not in details and "usage" not in details
        else:
            assert details["total_cost_usd"] == 0.125
            assert details["usage"]["total_tokens"] == 4
        if ledger is not None:
            assert ledger.events[-1].outcome == "error"
            assert ledger.known_cost_usd == 0.25
        for amount, total, unknown in [
            (0.0, 0.25, False),
            (None, 0.25, True),
            (0.0625, 0.3125, True),
        ]:
            assert (await ask()).unwrap() == "Which file?"
            if ledger is not None:
                assert ledger.events[-1].total_cost_usd == amount
                assert ledger.known_cost_usd == total
                assert ledger.has_unknown_cost is unknown

        task = asyncio.create_task(ask())
        await asyncio.wait_for(pause.wait(), timeout=5)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            assert task.cancelled()
        else:
            raise AssertionError("cancellation swallowed")
        assert len(attempts) == 7
        if ledger is not None:
            assert len(ledger.events) == 5 and ledger.known_cost_usd == 0.3125
        assert (await ask()).unwrap() == "Which file?"
        assert (await engine.complete_interview(state)).is_ok
        stopped = await ask()
        assert stopped.is_err and "already complete" in str(stopped.error)
        assert len(attempts) == len(streams)
        if ledger is not None:
            assert len({e.event_id for e in ledger.events}) == len(ledger.events) == 6
            assert ledger.known_cost_usd == 0.3125
        # A comparison point for observation only. No cap is passed to the engine.
        for amount in (math.nextafter(0.25, 0), 0.25, math.nextafter(0.25, math.inf)):
            state = (
                await engine.start_interview(
                    "Export invoices to CSV", interview_id=f"sample-{len(attempts)}"
                )
            ).unwrap()
            before = len(attempts)
            streams.extend([[terminal(amount)], [terminal(0.0)]])
            assert (await ask()).unwrap() == "Which file?"
            assert (await ask()).unwrap() == "Which file?"
            assert len(attempts) == before + 2
            if ledger is not None:
                assert state.usage_ledger.known_cost_usd == amount
                assert len(state.usage_ledger.events) == 2
        print(
            revision,
            "attempts",
            len(attempts),
            "error cost",
            details.get("total_cost_usd"),
            "ledger",
            ledger.known_cost_usd if ledger is not None else None,
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    _, revision, src = sys.argv
    sys.path.insert(0, str(Path(src).resolve(strict=True)))
    with TemporaryDirectory() as directory:
        root = Path(directory)
        os.environ.update(PATH=directory, HOME=directory)
        for name in ("claude", "codex", "ooo", "opencode", "gemini"):
            stub = root / name
            stub.write_text("#!/bin/sh\nexit 126\n")
            stub.chmod(0o700)
        sys.addaudithook(offline)
        asyncio.run(probe(root, revision))
        assert not BLOCKED, BLOCKED
