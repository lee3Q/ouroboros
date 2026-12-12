"""Single reported percentages through the Stage 1 acceptance gate."""

from decimal import Decimal
import json
from pathlib import Path
import sys

import pytest

from ouroboros.evaluation.mechanical import MechanicalConfig, parse_coverage_from_output
from ouroboros.evaluation.models import CheckType
from ouroboros.mcp.tools.run_evaluate_chain import is_evaluable_run_result
from ouroboros.mcp.types import ContentType, MCPContentItem, MCPToolResult
from tests.unit.evaluation.test_mechanical import _evaluate_stage1_only


@pytest.mark.asyncio
@pytest.mark.parametrize("form", ["colon", "total", "go-json", "pytest-summary"])
@pytest.mark.parametrize(
    "token",
    [
        "100",
        "100.0",
        "99.999999999999999",
        "99.99",
        "0",
        "-1",
        "101",
        "1e2",
        "100.000000000000001",
        "99.999999999999998",
        "99.99999999999999",
        "99." + "9" * 40,
    ],
)
async def test_single_percentage(tmp_path: Path, form: str, token: str) -> None:
    row = {
        "colon": f"Coverage: {token}%",
        "total": f"TOTAL 4 0 {token}%",
        "go-json": json.dumps(
            {"Action": "output", "Package": "p", "Output": f"coverage: {token}% of statements\n"}
        ),
        "pytest-summary": f"Required test coverage of 100% reached. Total coverage: {token}%",
    }[form]
    # Run eligibility is separate from parsing or judging the report.
    run = MCPToolResult(
        content=(MCPContentItem(type=ContentType.TEXT, text=row),), meta={"status": "completed"}
    )
    assert is_evaluable_run_result(run)
    number = Decimal(token)
    supported = form == "colon" or (form == "total" and token.isdigit())
    readable = supported and token != "1e2" and 0 <= number <= 100
    expected = ("approved" if number == 100 else "rejected") if readable else "unverified"
    score = parse_coverage_from_output(row)
    assert score == (float(number) / 100 if readable else None)
    result = await _evaluate_stage1_only(
        MechanicalConfig(
            coverage_command=(sys.executable, "-c", "import sys; print(sys.argv[1])", row),
            coverage_threshold=1.0,
            working_dir=tmp_path,
        )
    )
    stage = result.stage1_result
    assert stage is not None and stage.coverage_score == score
    check = next(c for c in stage.checks if c.check_type == CheckType.COVERAGE)
    assert check.details["return_code"] == 0
    assert check.executed is readable
    assert result.acceptance_state.value == expected, (score, check.message)
    assert result.final_approved is (expected == "approved")


@pytest.mark.asyncio
@pytest.mark.parametrize(("precision", "state"), [(0, "approved"), (2, "unverified")])
async def test_pytest_cov_report(tmp_path: Path, precision: int, state: str) -> None:
    (tmp_path / "sample.py").write_text("value = 1\n")
    (tmp_path / "test_sample.py").write_text(
        "import sample\ndef test_value(): assert sample.value == 1\n"
    )
    result = await _evaluate_stage1_only(
        MechanicalConfig(
            coverage_command=(
                sys.executable,
                "-m",
                "pytest",
                "-q",
                "--cov=sample",
                f"--cov-precision={precision}",
            ),
            coverage_threshold=1.0,
            working_dir=tmp_path,
        )
    )
    stage = result.stage1_result
    assert stage is not None
    check = next(c for c in stage.checks if c.check_type == CheckType.COVERAGE)
    assert check.details["return_code"] == 0, check.details
    row = next(
        line for line in check.details["stdout_tail"].splitlines() if line.startswith("TOTAL")
    )
    assert row.split() == ["TOTAL", "1", "0", "100.00%" if precision else "100%"]
    assert result.acceptance_state.value == state
    assert result.final_approved is (state == "approved")


@pytest.mark.asyncio
@pytest.mark.parametrize("token", ["69.999999999999999", "70.0", "70.01"])
async def test_default_threshold(tmp_path: Path, token: str) -> None:
    result = await _evaluate_stage1_only(
        MechanicalConfig(
            coverage_command=(sys.executable, "-c", f"print('Coverage: {token}%')"),
            working_dir=tmp_path,
        )
    )
    assert result.final_approved is (Decimal(token) >= 70)
    if Decimal(token) < 70:
        assert result.stage1_result is not None
        assert any(
            f"{token}% below threshold 70.0%" in c.message for c in result.stage1_result.checks
        )
