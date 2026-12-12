"""Reproduce the gap between passing slices and a working entry point (#3062).

Both components satisfy their own contracts. Only the assembled criterion
observes the unit conversion at the boundary. Exercise the real verify gate
with a fixed miniature project, without dispatching a model.
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from ouroboros.core.seed import AcceptanceCriterionSpec
from ouroboros.orchestrator.parallel_executor import ParallelACExecutor


@pytest.mark.asyncio
@pytest.mark.parametrize("convert", [False, True], ids=["missing-conversion", "correct-wiring"])
async def test_retry_time_requires_an_assembled_check(tmp_path: Path, convert: bool) -> None:
    (tmp_path / "clockwork.py").write_text(
        "def parse_ms(text):\n"
        "    return int(text.removesuffix('ms'))\n"
        "def schedule(seconds):\n"
        "    return 100 + seconds\n",
        encoding="utf-8",
    )
    delay = "parse_ms('2000ms')"
    if convert:
        delay += " // 1000"
    (tmp_path / "app.py").write_text(
        f"from clockwork import parse_ms, schedule\nprint('retry=%ds' % schedule({delay}))\n",
        encoding="utf-8",
    )
    executor = ParallelACExecutor(
        adapter=SimpleNamespace(
            working_directory=str(tmp_path),
            runtime_backend="claude",
            self_governs_rate_limit=True,
            permission_mode="acceptEdits",
        ),
        event_store=AsyncMock(),
        console=MagicMock(),
        enable_decomposition=False,
        run_verify_commands=True,
        verify_command_timeout_seconds=10,
    )
    for expression, expected in (("parse_ms('2000ms')", "2000"), ("schedule(3)", "103")):
        spec = AcceptanceCriterionSpec(
            description=expression,
            verify_command=f'python3 -B -c "from clockwork import parse_ms, schedule; print({expression})"',
            output_assertion=expected,
        )
        result = await executor._run_ac_verify_gate(spec=spec, cwd=str(tmp_path))
        assert result.passed, result.reason
        assert result.output_tail.strip() == expected

    assembled = AcceptanceCriterionSpec(
        description="At second 100 a 2000ms delay schedules the retry at second 102.",
        verify_command="python3 -B app.py",
        output_assertion="retry=102s",
    )
    result = await executor._run_ac_verify_gate(spec=assembled, cwd=str(tmp_path))
    assert result.output_tail.strip() == ("retry=102s" if convert else "retry=2100s")
    assert result.passed is convert
    if not convert:
        assert result.cause == "output_assertion_unmatched"
