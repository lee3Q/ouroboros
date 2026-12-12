"""Same four statements, two executions. Go events can only veto a reading."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

from ouroboros.evaluation.mechanical import MechanicalConfig, parse_coverage_from_output
from ouroboros.evaluation.models import CheckType
from tests.unit.evaluation.test_mechanical import _evaluate_stage1_only

_PROGRAM = """if __import__("sys").argv[1] == "full":
    x = 1
    y = 2
    z = x + y
"""
_COV = (sys.executable, "-m", "coverage")


@pytest.fixture(scope="module")
def reports(tmp_path_factory: pytest.TempPathFactory) -> Path:
    path = tmp_path_factory.mktemp("measure")
    for mode, expected in [("full", "100%"), ("partial", "25%")]:
        root = path / mode
        root.mkdir()
        (root / "sample.py").write_text(_PROGRAM, encoding="utf-8")
        subprocess.run((*_COV, "run", "sample.py", mode), cwd=root, check=True)
        report = subprocess.check_output((*_COV, "report"), cwd=root, text=True)
        assert report.splitlines()[-1].split() == [
            "TOTAL",
            "4",
            "0" if mode == "full" else "3",
            expected,
        ]
        (root / "report.txt").write_text(report, encoding="utf-8")
    return path


def _event(text: str, test: str = "A", package: str = "p") -> str:
    return json.dumps({"Action": "output", "Package": package, "Test": test, "Output": text}) + "\n"


def _interleave(row: str, cut: int, gap: str) -> str:
    return _event("log", "B") + _event(row[:cut]) + gap + _event(row[cut:])


@pytest.mark.parametrize("row", ["TOTAL 4 3 25%\n", "Coverage: 25.0%\n"])
@pytest.mark.parametrize("gap", [_event("ok\n", "B"), _event("ok\n", package="q")])
def test_all_fragment_boundaries(row: str, gap: str) -> None:
    for cut in range(1, len(row)):
        assert (
            parse_coverage_from_output("TOTAL 4 0 100%\n" + _interleave(row, cut, gap)) is None
        ), cut


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("case", "state"),
    [
        ("full", "approved"),
        ("partial", "rejected"),
        ("agree", "approved"),
        ("precision-conflict", "unverified"),
        ("low-colon", "rejected"),
        ("prose", "approved"),
        ("reverse", "unverified"),
        ("ansi", "unverified"),
        ("stderr", "unverified"),
        ("contiguous", "unverified"),
        ("other-test", "unverified"),
        ("other-package", "unverified"),
        ("other-package-stderr", "unverified"),
    ],
)
async def test_coverage_formats(reports: Path, case: str, state: str) -> None:
    root = reports / ("partial" if case == "partial" else "full")
    high = (reports / "full/report.txt").read_text()
    low = (reports / "partial/report.txt").read_text().splitlines()[-1] + "\n"
    colon = "Coverage:\t" + low.split()[-1][:-1] + ".0%\n"
    mixed = _interleave(low, 2, _event("ok\n", package="q"))
    stdout, stderr = {
        "agree": (high + "\tCoverage: 100.0%\n", ""),
        "precision-conflict": (high, "Coverage: 99.999999999999999%\n"),
        "low-colon": (colon, ""),
        "prose": (high + _interleave("Tests passed\n", 2, _event("ok\n", "B")), ""),
        "reverse": (colon + high, ""),
        "ansi": (high + "\x1b[31m" + low.rstrip() + "\x1b[0m\n", ""),
        "stderr": (high, low),
        "contiguous": (high + _interleave(low, 2, ""), ""),
        "other-test": (high + _interleave(colon, 3, _event("ok\n", "B")), ""),
        "other-package": (high + mixed, ""),
        "other-package-stderr": (high, mixed),
    }.get(case, ((root / "report.txt").read_text(), ""))
    command = (
        (*_COV, "report")
        if case in ("full", "partial")
        else (
            sys.executable,
            "-c",
            "import sys; sys.stdout.write(sys.argv[1]); sys.stderr.write(sys.argv[2])",
            stdout,
            stderr,
        )
    )
    result = await _evaluate_stage1_only(
        MechanicalConfig(coverage_command=command, working_dir=root)
    )
    stage = result.stage1_result
    assert stage is not None
    check = next(c for c in stage.checks if c.check_type == CheckType.COVERAGE)
    assert check.details["return_code"] == 0
    assert result.acceptance_state.value == state, (check.message, result.failure_reason)
    assert result.final_approved is (state == "approved")
    expected = {"approved": 1.0, "rejected": 0.25, "unverified": None}[state]
    assert stage.coverage_score == expected
    assert parse_coverage_from_output(stdout + "\n\n" + stderr) == expected
    if state == "unverified":
        assert not check.executed and check.details["coverage_unparsed"]
        assert "threshold 70.0% not verified" in check.message
        assert "unverified" in (result.failure_reason or "")
    elif state == "rejected":
        assert check.executed and "25.0% below threshold 70.0%" in check.message
        assert "coverage" in (result.failure_reason or "")
    else:
        assert check.executed and check.passed and result.failure_reason is None


@pytest.mark.skipif(not os.getenv("C8_GO"), reason="Set C8_GO to a Go compiler for native reports")
@pytest.mark.parametrize(("mode", "percent"), [("Partial", "25.0%"), ("Full", "100.0%")])
@pytest.mark.asyncio
async def test_native_go_refusal(tmp_path: Path, mode: str, percent: str) -> None:
    """Native Go summaries cannot establish approval, even at 100%."""
    (tmp_path / "go.mod").write_text("module example.org/sample\n")
    (tmp_path / "sample.go").write_text(
        "package sample\n" + "".join(f"func {name}() int {{ return 1 }}\n" for name in "ABCD")
    )
    (tmp_path / "sample_test.go").write_text(
        'package sample\nimport "testing"\n'
        "func TestPartial(t *testing.T) { A() }\n"
        "func TestFull(t *testing.T) { A(); B(); C(); D() }\n"
    )
    for flags in [(), ("-json",)]:
        command = (os.environ["C8_GO"], "test", "-cover", *flags, "-run", mode, ".")
        result = await _evaluate_stage1_only(
            MechanicalConfig(coverage_command=command, working_dir=tmp_path)
        )
        stage = result.stage1_result
        assert stage is not None
        check = next(c for c in stage.checks if c.check_type == CheckType.COVERAGE)
        assert check.details["return_code"] == 0
        assert f"coverage: {percent} of statements" in check.details["stdout_tail"]
        assert check.details["coverage_unparsed"]
        assert result.acceptance_state.value == "unverified" and not result.final_approved
