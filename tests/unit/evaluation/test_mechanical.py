"""Tests for Stage 1 mechanical verification."""

import asyncio
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import time
from unittest.mock import AsyncMock, patch

import pytest

from ouroboros.core.acceptance import AcceptanceState
from ouroboros.core.errors import ProviderError
from ouroboros.core.types import Result
from ouroboros.evaluation import mechanical as mechanical_module
from ouroboros.evaluation.mechanical import (
    CommandResult,
    MechanicalConfig,
    MechanicalVerifier,
    parse_coverage_from_output,
    run_command,
    run_mechanical_verification,
)
from ouroboros.evaluation.models import CheckType, EvaluationResult, MechanicalDisposition
from ouroboros.providers.base import CompletionConfig, CompletionResponse, Message

# Config with commands set for tests that need real/mocked command execution
_TEST_CONFIG = MechanicalConfig(
    lint_command=("echo", "lint-ok"),
    build_command=("echo", "build-ok"),
    test_command=("echo", "test-ok"),
    static_command=("echo", "static-ok"),
    coverage_command=("echo", "coverage-ok"),
)


class TestParseCoverageFromOutput:
    """Tests for coverage parsing."""

    def test_parse_total_percentage(self) -> None:
        """Parse coverage from TOTAL line."""
        output = """
        src/module.py     100      10    90%
        TOTAL            1000     100    90%
        """
        assert parse_coverage_from_output(output) == 0.90

    def test_parse_100_percent(self) -> None:
        """Parse 100% coverage."""
        output = "TOTAL   500   0   100%"
        assert parse_coverage_from_output(output) == 1.0

    def test_colored_non_table_prose_does_not_hide_supported_total(self) -> None:
        assert parse_coverage_from_output("\x1b[32mTests passed\x1b[0m\nTOTAL 10 0 100%") == 1.0

    def test_unrelated_lcov_like_words_preserve_supported_total(self) -> None:
        output = "daily: checks passed\nSF builds passed\nTOTAL 10 0 100%"
        assert parse_coverage_from_output(output) == 1.0

    def test_unrelated_xml_element_preserves_supported_total(self) -> None:
        assert (
            parse_coverage_from_output(
                "<coverage-example/><cov:coverage-example/>\nTOTAL 10 0 100%"
            )
            == 1.0
        )

    def test_unicode_non_control_prose_preserves_supported_total(self) -> None:
        assert parse_coverage_from_output("검사 성공 ✓\nTOTAL 10 0 100%") == 1.0

    def test_unrelated_go_json_output_does_not_hide_supported_total(self) -> None:
        output = (
            'TOTAL 10 0 100%\n{"Action":"output","Package":"p","Output":"ok\\n"}\n'
            '{"Action":"output","Package":"q","Output":"pass\\n"}'
        )
        assert parse_coverage_from_output(output) == 1.0

    def test_unrelated_non_output_json_without_package_preserves_total(self) -> None:
        output = 'TOTAL 10 0 100%\n{"Action":"pass"}\n{"message":"unrelated"}'
        assert parse_coverage_from_output(output) == 1.0

    def test_parse_0_percent(self) -> None:
        """Parse 0% coverage."""
        output = "TOTAL   500   500   0%"
        assert parse_coverage_from_output(output) == 0.0

    def test_parse_coverage_alternative_format(self) -> None:
        """Parse alternative Coverage: XX% format."""
        output = "Coverage: 85.5%"
        result = parse_coverage_from_output(output)
        assert result is not None
        assert abs(result - 0.855) < 0.001

    def test_parse_no_coverage_found(self) -> None:
        """Return None when no coverage found."""
        output = "All tests passed"
        assert parse_coverage_from_output(output) is None

    @pytest.mark.parametrize(
        "output",
        [
            "Required Coverage: 70%\nTOTAL   100   85   15.00%",
            "Coverage: 70% required\nTOTAL   100   85   15.00%",
            "Required Coverage: 70%",
            "Coverage: 999%",
            "TOTAL   100   0   101%",
            "TOTAL   10   0   100%\nTOTAL   100   85   15%",
            "Coverage: 100%\nCoverage: 15%",
            "TOTAL   10   0   100%\nTOTAL   100   85   15.00%",
            "TOTAL   10   0   100%\nTOTAL   100   85   40   30   15%",
            "TOTAL   100   20   80%\nCoverage: 15%",
        ],
        ids=[
            "requirement-beside-decimal-total",
            "requirement-line-beside-decimal-total",
            "requirement-only",
            "over-100-colon",
            "over-100-total",
            "conflicting-totals",
            "conflicting-colon",
            "readable-beside-decimal-total",
            "readable-beside-branch-total",
            "total-disagrees-with-colon",
        ],
    )
    def test_ambiguous_or_impossible_figures_are_unread(self, output: str) -> None:
        """A figure the output does not pin down is not a measurement."""
        assert parse_coverage_from_output(output) is None

    def test_unrelated_go_json_output_does_not_mask_a_supported_total(self) -> None:
        output = 'TOTAL 10 0 100%\n{"Action":"output","Package":"example.com/m","Output":"PASS\\n"}'
        assert parse_coverage_from_output(output) == 1.0

    @pytest.mark.parametrize(
        "output",
        ["TOTAL   100   20   80%\nTOTAL   100   20   80%", "TOTAL   100   20   80%\nCoverage: 80%"],
        ids=["repeated-total", "total-agrees-with-colon"],
    )
    def test_agreeing_figures_are_one_reading(self, output: str) -> None:
        assert parse_coverage_from_output(output) == 0.80


class TestMechanicalConfig:
    """Tests for MechanicalConfig."""

    def test_default_values(self) -> None:
        """Verify default configuration values."""
        config = MechanicalConfig()
        assert config.coverage_threshold == 0.7
        assert config.timeout_seconds == 300
        assert config.working_dir is None
        assert config.lint_command is None
        assert config.build_command is None
        assert config.test_command is None
        assert config.static_command is None
        assert config.coverage_command is None

    def test_custom_values(self) -> None:
        """Create config with custom values."""
        from pathlib import Path

        config = MechanicalConfig(
            coverage_threshold=0.8,
            timeout_seconds=60,
            working_dir=Path("/tmp"),
        )
        assert config.coverage_threshold == 0.8
        assert config.timeout_seconds == 60
        assert config.working_dir == Path("/tmp")


class TestCommandResult:
    """Tests for CommandResult."""

    def test_creation(self) -> None:
        """Create CommandResult."""
        result = CommandResult(
            return_code=0,
            stdout="output",
            stderr="",
        )
        assert result.return_code == 0
        assert result.timed_out is False

    def test_timeout(self) -> None:
        """Create timed out CommandResult."""
        result = CommandResult(
            return_code=-1,
            stdout="",
            stderr="Timeout",
            timed_out=True,
        )
        assert result.timed_out is True


class TestRunCommand:
    """Tests for run_command function."""

    @pytest.mark.asyncio
    async def test_successful_command(self) -> None:
        """Run successful command."""
        result = await run_command((sys.executable, "-c", "print('hello')"), timeout=5)
        assert result.return_code == 0
        assert "hello" in result.stdout
        assert result.timed_out is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "windows",
        [
            False,
            True,
        ],
        ids=["posix-process-group", "windows-direct-child"],
    )
    async def test_cancelled_command_kills_child_process(
        self,
        monkeypatch: pytest.MonkeyPatch,
        windows: bool,
    ) -> None:
        """Outer evaluation deadlines must not leave mechanical subprocesses alive."""
        if not windows and sys.platform == "win32":
            pytest.skip("POSIX process groups are not available on Windows")

        class FakeProcess:
            returncode: int | None = None
            pid = 424242

            def __init__(self) -> None:
                self.killed = False
                self.waited = False

            async def communicate(self):
                await asyncio.Event().wait()

            def kill(self) -> None:
                self.killed = True
                self.returncode = -9

            async def wait(self) -> int:
                self.waited = True
                return self.returncode or 0

        fake_process = FakeProcess()
        spawn_kwargs: dict[str, object] = {}
        group_kills: list[tuple[int, int]] = []

        async def fake_create_subprocess_exec(*_args, **kwargs):
            spawn_kwargs.update(kwargs)
            return fake_process

        def fake_killpg(pgid: int, sig: int) -> None:
            group_kills.append((pgid, sig))
            fake_process.returncode = -9

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
        monkeypatch.setattr(mechanical_module, "_running_on_windows", lambda: windows)
        monkeypatch.setattr(mechanical_module.os, "killpg", fake_killpg, raising=False)

        task = asyncio.create_task(run_command(("long-running",), timeout=999))
        await asyncio.sleep(0)
        task.cancel()

        with pytest.raises(asyncio.CancelledError):
            await task
        assert fake_process.waited is True
        if windows:
            assert "start_new_session" not in spawn_kwargs
            assert fake_process.killed is True
            assert group_kills == []
        else:
            assert spawn_kwargs["start_new_session"] is True
            assert group_kills == [(FakeProcess.pid, signal.SIGKILL)]
            assert fake_process.killed is False

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("windows", "expected_kills"),
        [
            (False, 1),
            (True, 2),
        ],
        ids=["posix-process-group", "windows-direct-child"],
    )
    async def test_kill_reap_wait_is_bounded_and_falls_back_to_direct_kill(
        self,
        monkeypatch: pytest.MonkeyPatch,
        windows: bool,
        expected_kills: int,
    ) -> None:
        """A wait that never resolves (a pipe held elsewhere) must not hang cleanup."""
        if not windows and sys.platform == "win32":
            pytest.skip("POSIX process groups are not available on Windows")

        class StuckProcess:
            returncode: int | None = None
            pid = 424243

            def __init__(self) -> None:
                self.kills = 0
                self.wait_calls = 0

            async def communicate(self):
                await asyncio.Event().wait()

            def kill(self) -> None:
                self.kills += 1

            async def wait(self) -> int:
                self.wait_calls += 1
                await asyncio.Event().wait()
                return 0

        stuck = StuckProcess()
        group_kills: list[tuple[int, int]] = []

        async def fake_create_subprocess_exec(*_args, **_kwargs):
            return stuck

        monkeypatch.setattr(asyncio, "create_subprocess_exec", fake_create_subprocess_exec)
        monkeypatch.setattr(mechanical_module, "_running_on_windows", lambda: windows)
        monkeypatch.setattr(
            mechanical_module.os,
            "killpg",
            lambda pgid, sig: group_kills.append((pgid, sig)),
            raising=False,
        )
        monkeypatch.setattr(mechanical_module, "_KILL_REAP_SECONDS", 0.05)

        result = await asyncio.wait_for(run_command(("stuck",), timeout=1), timeout=10)

        assert result.return_code == -1
        assert result.timed_out is True
        assert result.stderr == "Command timed out"
        # The bounded reap wait ran, then the fallback wait ran and was abandoned.
        assert stuck.wait_calls == 2
        # POSIX signals the group first, so only the fallback kills the child
        # directly; Windows kills the child both times.
        assert stuck.kills == expected_kills
        assert group_kills == ([] if windows else [(StuckProcess.pid, signal.SIGKILL)])

    @pytest.mark.asyncio
    async def test_failed_command(self) -> None:
        """Run failing command."""
        result = await run_command((sys.executable, "-c", "raise SystemExit(7)"), timeout=5)
        assert result.return_code == 7

    @pytest.mark.asyncio
    async def test_command_not_found(self) -> None:
        """Handle command not found."""
        result = await run_command(("nonexistent_command_xyz",), timeout=5)
        assert result.return_code == -1
        assert "not found" in result.stderr.lower() or "Command not found" in result.stderr

    @pytest.mark.asyncio
    async def test_command_strips_nested_mcp_sentinel(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Mechanical checks should not inherit the MCP server recursion sentinel."""
        monkeypatch.setenv("_OUROBOROS_NESTED", "1")

        result = await run_command(
            (
                sys.executable,
                "-c",
                "import os; print(os.environ.get('_OUROBOROS_NESTED', 'missing'))",
            ),
            timeout=5,
        )

        assert result.return_code == 0
        assert result.stdout.strip() == "missing"


# Outer guard for the real-subprocess cleanup tests: a regression must fail the
# test, not hang the suite the way it hung the caller.
_CLEANUP_GUARD_SECONDS = 20.0


def _process_is_running(pid: int) -> bool:
    """Whether ``pid`` is alive. A zombie has exited and released its pipes."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    state = subprocess.run(
        ["ps", "-o", "stat=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return bool(state) and not state.startswith("Z")


async def _wait_until_gone(pid: int, seconds: float = 5.0) -> bool:
    # SIGKILL delivery and re-parenting are asynchronous; allow a short window.
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if not _process_is_running(pid):
            return True
        await asyncio.sleep(0.05)
    return not _process_is_running(pid)


async def _read_pid(path: Path, seconds: float = 10.0) -> int:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if path.exists() and path.read_text().strip():
            return int(path.read_text().strip())
        await asyncio.sleep(0.02)
    raise AssertionError(f"descendant never wrote its pid to {path}")


def _kill_recorded(pid_file: Path) -> None:
    """Do not leak the test's descendant, even when the assertion under test failed."""
    text = pid_file.read_text().strip() if pid_file.exists() else ""
    if text and _process_is_running(int(text)):
        try:
            os.kill(int(text), signal.SIGKILL)
        except ProcessLookupError:
            pass


def _grandchild_holding_output(parent_tail: str) -> tuple[str, ...]:
    """A shell whose background ``sleep`` inherits, and keeps, its stdout/stderr."""
    return ("sh", "-c", f'sleep 60 & echo $! > "$1"; {parent_tail}', "sh")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX process groups and sessions")
class TestRunCommandDescendantCleanup:
    """A command's descendants must not outlive cleanup or hang the caller.

    Reproduces a test runner that leaves a server running: the descendant keeps
    the command's stdout/stderr pipes open, so asyncio never sees EOF.
    """

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "parent_tail",
        ["sleep 60", "exit 0"],
        ids=["parent-still-running", "parent-exited-first"],
    )
    async def test_timeout_kills_descendant_holding_the_output_pipes(
        self, tmp_path: Path, parent_tail: str
    ) -> None:
        pid_file = tmp_path / "grandchild.pid"
        try:
            started = time.monotonic()
            result = await asyncio.wait_for(
                run_command((*_grandchild_holding_output(parent_tail), str(pid_file)), timeout=1),
                timeout=_CLEANUP_GUARD_SECONDS,
            )
            elapsed = time.monotonic() - started
            grandchild = await _read_pid(pid_file)

            assert result.timed_out is True
            assert result.return_code == -1
            assert result.stderr == "Command timed out"
            assert elapsed < 5, f"run_command returned after {elapsed:.1f}s"
            assert await _wait_until_gone(grandchild), "descendant outlived the timeout"
        finally:
            _kill_recorded(pid_file)

    @pytest.mark.asyncio
    async def test_cancellation_kills_descendant_holding_the_output_pipes(
        self, tmp_path: Path
    ) -> None:
        pid_file = tmp_path / "grandchild.pid"
        try:
            task = asyncio.create_task(
                run_command((*_grandchild_holding_output("sleep 60"), str(pid_file)), timeout=60)
            )
            grandchild = await _read_pid(pid_file)
            task.cancel()

            started = time.monotonic()
            with pytest.raises(asyncio.CancelledError):
                await asyncio.wait_for(task, timeout=_CLEANUP_GUARD_SECONDS)
            elapsed = time.monotonic() - started

            assert elapsed < 5, f"cancellation cleanup took {elapsed:.1f}s"
            assert await _wait_until_gone(grandchild), "descendant outlived cancellation"
        finally:
            _kill_recorded(pid_file)

    @pytest.mark.asyncio
    async def test_descendant_that_left_the_group_cannot_hang_the_caller(
        self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """The group kill cannot reach a descendant that called setsid; the wait is bounded."""
        monkeypatch.setattr(mechanical_module, "_KILL_REAP_SECONDS", 0.5)
        pid_file = tmp_path / "escaped.pid"
        escape = (
            "import os, sys, time; os.setsid(); "
            "open(sys.argv[1], 'w').write(str(os.getpid())); time.sleep(60)"
        )
        # The shell waits for the escape to finish before it sleeps, so the
        # timeout always fires with the descendant outside the group.
        script = '"$1" -S -c "$2" "$3" & while [ ! -s "$3" ]; do sleep 0.05; done; sleep 60'
        try:
            started = time.monotonic()
            result = await asyncio.wait_for(
                run_command(
                    ("sh", "-c", script, "sh", sys.executable, escape, str(pid_file)),
                    timeout=3,
                ),
                timeout=_CLEANUP_GUARD_SECONDS,
            )
            elapsed = time.monotonic() - started
            escaped = await _read_pid(pid_file)

            assert result.timed_out is True
            assert result.stderr == "Command timed out"
            # 3s timeout + 0.5s bounded reap; never the escaped sleep's 60s.
            assert elapsed < 8, f"run_command returned after {elapsed:.1f}s"
            assert _process_is_running(escaped), "the escaped descendant should be out of reach"
        finally:
            _kill_recorded(pid_file)
            # Let the event loop observe the pipes closing before it is torn down.
            await asyncio.sleep(0.2)


class TestMechanicalVerifier:
    """Tests for MechanicalVerifier class."""

    @pytest.mark.asyncio
    async def test_verify_generates_events(self) -> None:
        """Verify generates start and complete events."""
        with patch(
            "ouroboros.evaluation.mechanical.run_command",
            new_callable=AsyncMock,
        ) as mock_run:
            mock_run.return_value = CommandResult(0, "OK", "")

            verifier = MechanicalVerifier(_TEST_CONFIG)
            result = await verifier.verify("exec-1", checks=[CheckType.LINT])

            assert result.is_ok
            mech_result, events = result.value
            assert len(events) == 2
            assert events[0].type == "evaluation.stage1.started"
            assert events[1].type == "evaluation.stage1.completed"

    @pytest.mark.asyncio
    async def test_verify_all_pass(self) -> None:
        """All checks passing."""
        with patch(
            "ouroboros.evaluation.mechanical.run_command",
            new_callable=AsyncMock,
        ) as mock_run:
            mock_run.return_value = CommandResult(0, "All OK", "")

            verifier = MechanicalVerifier(_TEST_CONFIG)
            result = await verifier.verify(
                "exec-1",
                checks=[CheckType.LINT, CheckType.BUILD],
            )

            assert result.is_ok
            mech_result, _ = result.value
            assert mech_result.passed is True
            assert len(mech_result.checks) == 2
            assert all(c.passed for c in mech_result.checks)

    @pytest.mark.asyncio
    async def test_verify_one_fails(self) -> None:
        """One check failing marks overall as failed."""
        with patch(
            "ouroboros.evaluation.mechanical.run_command",
            new_callable=AsyncMock,
        ) as mock_run:
            # First call passes, second fails
            mock_run.side_effect = [
                CommandResult(0, "OK", ""),
                CommandResult(1, "", "Error"),
            ]

            verifier = MechanicalVerifier(_TEST_CONFIG)
            result = await verifier.verify(
                "exec-1",
                checks=[CheckType.LINT, CheckType.BUILD],
            )

            assert result.is_ok
            mech_result, _ = result.value
            assert mech_result.passed is False
            assert len(mech_result.failed_checks) == 1

    @pytest.mark.asyncio
    async def test_verify_failed_check_preserves_command_and_output_tail(self) -> None:
        """Failed checks keep tail diagnostics instead of only the noisy prefix."""
        with patch(
            "ouroboros.evaluation.mechanical.run_command",
            new_callable=AsyncMock,
        ) as mock_run:
            mock_run.return_value = CommandResult(
                1,
                "prefix\n" + ("." * 700) + "\nFAILED tests/test_example.py::test_case",
                "stderr prefix\n" + ("x" * 700) + "\nAssertionError: boom",
            )

            verifier = MechanicalVerifier(_TEST_CONFIG)
            result = await verifier.verify("exec-1", checks=[CheckType.TEST])

            assert result.is_ok
            mech_result, _ = result.value
            details = mech_result.checks[0].details
            assert details["command"] == ["echo", "test-ok"]
            assert "FAILED tests/test_example.py::test_case" in details["stdout_tail"]
            assert "AssertionError: boom" in details["stderr_tail"]
            assert "FAILED tests/test_example.py::test_case" not in details["stdout_preview"]

    @pytest.mark.asyncio
    async def test_verify_coverage_below_threshold(self) -> None:
        """Coverage below threshold marks check as failed."""
        with patch(
            "ouroboros.evaluation.mechanical.run_command",
            new_callable=AsyncMock,
        ) as mock_run:
            # Return coverage output with 50% (below 70% threshold)
            mock_run.return_value = CommandResult(
                0,
                "TOTAL   100   50   50%",
                "",
            )

            config = MechanicalConfig(
                coverage_threshold=0.7,
                coverage_command=("echo", "coverage"),
            )
            verifier = MechanicalVerifier(config)
            result = await verifier.verify("exec-1", checks=[CheckType.COVERAGE])

            assert result.is_ok
            mech_result, _ = result.value
            assert mech_result.passed is False
            assert mech_result.coverage_score == 0.5

    @pytest.mark.asyncio
    async def test_verify_coverage_above_threshold(self) -> None:
        """Coverage above threshold passes."""
        with patch(
            "ouroboros.evaluation.mechanical.run_command",
            new_callable=AsyncMock,
        ) as mock_run:
            mock_run.return_value = CommandResult(
                0,
                "TOTAL   100   20   80%",
                "",
            )

            config = MechanicalConfig(
                coverage_threshold=0.7,
                coverage_command=("echo", "coverage"),
            )
            verifier = MechanicalVerifier(config)
            result = await verifier.verify("exec-1", checks=[CheckType.COVERAGE])

            assert result.is_ok
            mech_result, _ = result.value
            assert mech_result.passed is True
            assert mech_result.coverage_score == 0.8

    @pytest.mark.asyncio
    async def test_verify_timeout_handling(self) -> None:
        """Timeout is handled gracefully."""
        with patch(
            "ouroboros.evaluation.mechanical.run_command",
            new_callable=AsyncMock,
        ) as mock_run:
            mock_run.return_value = CommandResult(
                -1,
                "",
                "Command timed out",
                timed_out=True,
            )

            verifier = MechanicalVerifier(_TEST_CONFIG)
            result = await verifier.verify("exec-1", checks=[CheckType.TEST])

            assert result.is_ok
            mech_result, _ = result.value
            assert mech_result.passed is False
            assert "timed out" in mech_result.checks[0].message.lower()

            # Timeout failures must carry the same command/cwd diagnostics as
            # other failures so the formatter can show which check hung.
            timeout_details = mech_result.checks[0].details
            assert timeout_details["timed_out"] is True
            assert timeout_details["command"] == ["echo", "test-ok"]
            assert "working_dir" in timeout_details

    @pytest.mark.asyncio
    async def test_verify_skips_unconfigured_checks(self) -> None:
        """Checks with no command configured are skipped (passed with skip message)."""
        config = MechanicalConfig()  # All commands are None
        verifier = MechanicalVerifier(config)
        result = await verifier.verify(
            "exec-1",
            checks=[CheckType.LINT, CheckType.BUILD, CheckType.TEST],
        )

        assert result.is_ok
        mech_result, _ = result.value
        assert mech_result.passed is True
        assert all(c.passed for c in mech_result.checks)
        assert all("skipped" in c.message.lower() for c in mech_result.checks)


class TestRunMechanicalVerification:
    """Tests for convenience function."""

    @pytest.mark.asyncio
    async def test_convenience_function(self) -> None:
        """Test the convenience function works."""
        with patch(
            "ouroboros.evaluation.mechanical.run_command",
            new_callable=AsyncMock,
        ) as mock_run:
            mock_run.return_value = CommandResult(0, "OK", "")

            result = await run_mechanical_verification(
                "exec-1",
                checks=[CheckType.LINT],
            )

            assert result.is_ok


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX virtualenv layout")
def test_run_command_resolves_tools_from_the_main_worktree_venv(tmp_path) -> None:
    """A task worktree lacks the gitignored ``.venv``; the command uses the main tree's."""
    main = tmp_path / "project"
    bin_dir = main / ".venv" / "bin"
    bin_dir.mkdir(parents=True)
    (main / ".venv" / "pyvenv.cfg").write_text("home = /usr/bin\n")
    for name, body in (("python3", ""), ("projtool", "echo PROJECT_VENV_TOOL")):
        (bin_dir / name).write_text(f"#!/bin/sh\n{body}\n")
        (bin_dir / name).chmod(0o755)
    gitdir = main / ".git" / "worktrees" / "orch_1"
    gitdir.mkdir(parents=True)
    worktree = tmp_path / "worktrees" / "orch_1"
    worktree.mkdir(parents=True)
    (worktree / ".git").write_text(f"gitdir: {gitdir}\n")

    result = asyncio.run(run_command(("projtool",), timeout=30, working_dir=worktree))

    assert result.return_code == 0, result.stderr
    assert "PROJECT_VENV_TOOL" in result.stdout


# Unsupported or ambiguous reports cannot establish that coverage met the threshold,
# even when the command also prints a readable, passing measurement.
_UNPARSED_COVERAGE_OUTPUTS = {
    "markdown coverage conflicting with TOTAL": (
        "TOTAL 1 0 100%\n| **TOTAL** |    **4** |    **3** | **25%** |"
    ),
    "colored markdown coverage conflicting with TOTAL": (
        "TOTAL 1 0 100%\n\x1b[31m| **TOTAL** | **4** | **3** | **25%** |\x1b[0m"
    ),
    "markdown branch coverage conflicting with TOTAL": (
        "| **TOTAL** | **4** | **3** | **2** | **1** | **33.33%** |    |\nTOTAL 1 0 100%"
    ),
    "go json split markdown coverage conflicting with TOTAL": (
        'TOTAL 1 0 100%\n{"Action":"output","Package":"p","Output":"| **TO"}\n'
        '{"Action":"output","Package":"p","Output":"TAL** | **4** | **3** | **25%** |"}'
    ),
    "pytest-cov --cov-branch": (
        "Name  Stmts Miss Branch BrPart Cover\nTOTAL   100   85   40   30   15%"
    ),
    "pytest-cov precision=2": "TOTAL   100   85   15.00%",
    "go test -cover": "ok  \texample.com/m\t0.002s\tcoverage: 15.0% of statements",
    "colored TOTAL conflicting with TOTAL": ("TOTAL 10 0 100%\n\x1b[31mTOTAL 10 8 20%\x1b[0m"),
    "split SGR TOTAL conflicting with TOTAL": ("TOTAL 10 0 100%\nTO\x1b[31mTAL 10 8 20%\x1b[0m"),
    "go json coverage conflicting with TOTAL": (
        "TOTAL 10 0 100%\n"
        '{"Action":"output","Package":"example.com/m",'
        '"Output":"coverage: 15.0% of statements\\n"}'
    ),
    "go json TOTAL conflicting with TOTAL": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p","Output":"TOTAL 10 8 20%\\n"}'
    ),
    "go json TOTAL without package": (
        'TOTAL 10 0 100%\n{"Action":"output","Output":"TOTAL 10 8 20%\\n"}'
    ),
    "go json TOTAL null package": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":null,"Output":"TOTAL 10 8 20%\\n"}'
    ),
    "split go json TOTAL without package": (
        'TOTAL 10 0 100%\n{"Action":"output","Output":"TO"}\n'
        '{"Action":"output","Output":"TAL 10 8 20%\\n"}'
    ),
    "go json output missing text": 'TOTAL 10 0 100%\n{"Action":"output","Package":"p"}',
    "split go json TOTAL conflicting with TOTAL": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p","Output":"TO"}\n'
        '{"Action":"output","Package":"p","Output":"TAL 10 8 20%\\n"}'
    ),
    "colored go json TOTAL conflicting with TOTAL": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p",'
        '"Output":"\\u001b[31mTOTAL 10 8 20%\\u001b[0m\\n"}'
    ),
    "go json package summary conflicting with TOTAL": (
        "TOTAL 10 0 100%\n"
        '{"Action":"output","Package":"example.com/m",'
        '"Output":"ok\\texample.com/m\\t0.002s\\tcoverage: 15.0% of statements\\n"}'
    ),
    "split go json conflicting with TOTAL": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p","Output":"cover"}\n'
        '{"Action":"output","Package":"p","Output":"age: 15% of statements\\n"}'
    ),
    "colored go json conflicting with TOTAL": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p",'
        '"Output":"\\u001b[31mcoverage: 15% of statements\\u001b[0m\\n"}'
    ),
    "colored go plain conflicting with TOTAL": (
        "TOTAL 10 0 100%\n\x1b[31mok p 0.1s coverage: 15% of statements\x1b[0m"
    ),
    "unknown escape before go report": (
        "TOTAL 10 0 100%\n\x1b[?25lok p 0.1s coverage: 15% of statements"
    ),
    "c1 csi before go report": ("TOTAL 10 0 100%\n\x9b?25lok p 0.1s coverage: 15% of statements"),
    "c1 sgr before go report": ("TOTAL 10 0 100%\n\x9b31mok p 0.1s coverage: 15% of statements"),
    "escaped c1 inside go json": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p",'
        '"Output":"\\u009b?25lok p 0.1s coverage: 15% of statements\\n"}'
    ),
    "go conflicting with TOTAL": (
        "TOTAL 10 0 100%\nok  \texample.com/m\t0.002s\tcoverage: 15.0% of statements"
    ),
    "lowercase coverage conflicting with TOTAL": "TOTAL 10 0 100%\ncoverage: 15% of statements",
    "capitalized go coverage conflict": (
        "TOTAL 10 0 100%\nok example.com/m (cached) Coverage: 15% of statements"
    ),
    "jest --coverage": "All files |   15.2 |   10.1 |   12.3 |   15.2 |",
    "node spec coverage conflicting with TOTAL": (
        "TOTAL 10 0 100%\nℹ all files | 12.50 | 66.67 | 100.00 |"
    ),
    "node tap coverage conflicting with TOTAL": (
        "TOTAL 10 0 100%\n# all files | 12.50 | 66.67 | 100.00 |"
    ),
    "jest conflicting with TOTAL": (
        "TOTAL 10 0 100%\nAll files |   15.2 |   10.1 |   12.3 |   15.2 |"
    ),
    "colored jest conflicting with TOTAL": (
        "TOTAL 10 0 100%\n\x1b[31mAll files\x1b[0m | 15.2 | 10.1 | 12.3 | 15.2 |"
    ),
    "malformed ANSI table beside TOTAL": (
        "TOTAL 10 0 100%\n\x1b[" + "3" * 33 + "mAll files | 15.2 | 10.1 | 12.3 | 15.2 |"
    ),
    # Exceed the explicit row limit rather than depending on the interpreter's
    # JSON recursion limit, which differs across Python versions.
    "oversized deep JSON beside TOTAL": "TOTAL 10 0 100%\n" + '{"x":' * 11000 + "0" + "}" * 11000,
    "malformed JSON beside TOTAL": 'TOTAL 10 0 100%\n{"Action":"output",',
    "excess JSON events beside TOTAL": (
        "TOTAL 10 0 100%\n" + '{"Action":"output","Package":"p","Output":"x"}\n' * 257
    ),
    "coverage.py XML conflicting with TOTAL": (
        'TOTAL 10 0 100%\n<?xml version="1.0" ?>\n'
        '<coverage version="7.13.5" line-rate="0.8">\n</coverage>\n'
    ),
    "inline XML declaration and coverage": (
        'TOTAL 10 0 100%\n<?xml version="1.0"?><coverage line-rate="0.8"/>\n'
    ),
    "nested coverage XML element": (
        'TOTAL 10 0 100%\n<report><coverage line-rate="0.8"/></report>\n'
    ),
    "partial embedded coverage element": "TOTAL 10 0 100%\n<report><coverage\n",
    "namespaced coverage XML conflicting with TOTAL": (
        'TOTAL 10 0 100%\n<cov:coverage xmlns:cov="urn:cov" line-rate="0.8"/>\n'
    ),
    "unicode namespaced coverage XML": (
        'TOTAL 10 0 100%\n<보고:coverage xmlns:보고="urn:cov" line-rate="0.8"/>\n'
    ),
    "colored namespaced coverage XML": (
        'TOTAL 10 0 100%\n\x1b[31m<cov:coverage line-rate="0.8"/>\x1b[0m\n'
    ),
    "namespaced coverage XML split across go events": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p","Output":"<cov:cov"}\n'
        '{"Action":"output","Package":"p","Output":"erage/>\\n"}'
    ),
    "colored coverage XML conflicting with TOTAL": (
        'TOTAL 10 0 100%\n\x1b[32m<coverage line-rate="0.8">\x1b[0m\n'
    ),
    "coverage XML split across go events": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p","Output":"<cover"}\n'
        '{"Action":"output","Package":"p","Output":"age line-rate=\\"0.8\\">\\n"}'
    ),
    "node lcov conflicting with TOTAL": (
        "TOTAL 10 0 100%\nTN:\nSF:src/subject.js\nDA:1,1\nDA:2,0\nLH:1\nLF:2\nend_of_record\n"
    ),
    "colored lcov source beside TOTAL": ("TOTAL 10 0 100%\n\x1b[32mSF:src/subject.js\x1b[0m\n"),
    "lcov counters beside TOTAL": "TOTAL 10 0 100%\nLH:1\nLF:2\n",
    **{
        f"lcov {name} partial record": f"TOTAL 10 0 100%\n{row}\n"
        for name, row in {
            "line": "DA:1,0",
            "branch": "BRDA:12,0,1,0",
            "function": "FN:7,foo",
            "function-hit": "FNDA:0,foo",
            "test-name": "TN:",
            "version": "VER:123",
            "truncated-line": "DA:",
            "truncated-source": "SF:",
            "truncated-count": "LF:",
            "record-end": "end_of_record",
        }.items()
    },
    "lcov output split across go events": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p","Output":"SF"}\n'
        '{"Action":"output","Package":"p","Output":":src/x.js\\n"}'
    ),
    "cargo tarpaulin": "15.00% coverage, 15/100 lines covered",
    "tarpaulin conflicting with TOTAL": "TOTAL 10 0 100%\n15.00% coverage, 15/100 lines covered",
    "colored tarpaulin conflicting with TOTAL": (
        "TOTAL 10 0 100%\n\x1b[31m15.00% coverage, 15/100 lines covered\x1b[0m"
    ),
    "tarpaulin output split across go events": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p","Output":"15.00% cov"}\n'
        '{"Action":"output","Package":"p","Output":"erage, 15/100 lines covered\\n"}'
    ),
    "coverage report --format=total": "15",
    "bare total conflicting with TOTAL": "TOTAL 10 0 100%\n15\n",
    "bare decimal conflicting with TOTAL": "TOTAL 10 0 100%\n15.00\n",
    "bare percentage conflicting with TOTAL": "TOTAL 10 0 100%\n15%\n",
    "colored bare percentage conflicting with TOTAL": "TOTAL 10 0 100%\n\x1b[31m15%\x1b[0m\n",
    "bare total split across go events": (
        'TOTAL 10 0 100%\n{"Action":"output","Package":"p","Output":"1"}\n'
        '{"Action":"output","Package":"p","Output":"5\\n"}'
    ),
    "no output": "",
    "requirement beside decimal TOTAL": "Required Coverage: 70%\nTOTAL   100   85   15.00%",
    "coverage over 100%": "Coverage: 999%",
    "conflicting TOTAL rows": "TOTAL   10   0   100%\nTOTAL   100   85   15%",
    "readable beside decimal TOTAL": "TOTAL   10   0   100%\nTOTAL   100   85   15.00%",
    "trailing requirement": "Coverage: 70% required",
    "parenthesized requirement": "Coverage: 70% (minimum required)",
    "requirement beside measurement": "Coverage: 70% required\nCoverage: 80%",
    "TOTAL trailing requirement": "TOTAL 100 0 100% required",
    "malformed coverage beside measurement": "Coverage: unknown\nCoverage: 80%",
    "space before coverage colon": "TOTAL 100 20 80%\nCoverage : 15%",
    "tab before coverage colon": "TOTAL 100 20 80%\nCoverage\t: 15%",
    "spaces before coverage colon": "TOTAL 100 20 80%\nCoverage  : 15%",
    "coverage prefix whitespace with CRLF": "TOTAL 100 20 80%\r\n\tCoverage \t: 15%\r\n",
    "spaced coverage colon with unknown value": "TOTAL 100 20 80%\nCoverage : unknown",
    "requirement label alone": "Coverage requirement: 70%",
    "requirement prose alone": "Coverage must reach 70%",
    **{
        name: f"TOTAL 100 20 80%\n{row}"
        for name, row in {
            "missing colon": "Coverage 15%",
            "missing colon and whitespace": "Coverage15%",
            "missing colon with CRLF": "\tCoverage\t15%\r",
            "equals separator": "Coverage = 15%",
            "semicolon separator": "Coverage; 15%",
            "pipe separator": "Coverage | 15%",
            "unrecognized punctuation separator": "Coverage ! 15%",
            "duplicated separator": "Coverage:: 15%",
            "missing numeric value": "Coverage %",
            "missing entire measurement": "Coverage",
            "missing numeric value after colon": "Coverage: %",
            "negative numeric value": "Coverage -15%",
            "explicit positive sign": "Coverage +15%",
            "separated sign": "Coverage + 15%",
            "duplicated sign": "Coverage --15%",
            "missing integral part": "Coverage .15%",
            "missing fractional part": "Coverage 15.%",
            "duplicated decimal point": "Coverage 1..5%",
            "comma decimal": "Coverage 15,0%",
            "exponential value": "Coverage 1e1%",
            "nonfinite value": "Coverage NaN%",
            "infinite value": "Coverage inf%",
            "missing percent unit": "Coverage 15",
            "malformed percent unit": "Coverage 15pct",
            "repeated percent unit": "Coverage 15%%",
            "unit without value": "Coverage percent",
            "numeric requirement suffix": "Coverage 15% required",
        }.items()
    },
}


def _printing(text: str) -> tuple[str, ...]:
    return (sys.executable, "-c", f"import sys; sys.stdout.write({text!r})")


class _UnexpectedLLMAdapter:
    async def complete(
        self, messages: list[Message], config: CompletionConfig
    ) -> Result[CompletionResponse, ProviderError]:
        pytest.fail("Stage 1-only evaluation must not call an LLM")


async def _evaluate_stage1_only(config: MechanicalConfig) -> EvaluationResult:
    from ouroboros.evaluation import EvaluationContext, EvaluationPipeline, PipelineConfig

    pipeline = EvaluationPipeline(
        llm_adapter=_UnexpectedLLMAdapter(),
        config=PipelineConfig(stage2_enabled=False, stage3_enabled=False, mechanical=config),
    )
    context = EvaluationContext(
        execution_id="exec-cov",
        seed_id="seed-cov",
        current_ac="Coverage is at least 70%",
        artifact="x",
    )
    result = await pipeline.evaluate(context)
    assert result.is_ok, result
    return result.value


class TestUnparsedCoverageIsNotEvidence:
    """A coverage command that exits 0 without a readable figure decides nothing."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("with_passing_test", [False, True], ids=["alone", "with-test"])
    @pytest.mark.parametrize("stream", ["stdout", "stderr"])
    @pytest.mark.parametrize(
        "prefix",
        [chr(n) for n in [*range(9), *range(14, 27), 31, 127]]
        + ["\u200b", "\ufeff", "\u00ad", "\u200e", "\u2060", "\ufffd"],
        ids=lambda prefix: f"U+{ord(prefix):04X}",
    )
    async def test_hidden_prefix_total_is_not_approved(
        self, prefix: str, stream: str, with_passing_test: bool
    ) -> None:
        low = prefix + "TOTAL 10 8 20%\n"
        stdout = "TOTAL 10 0 100%\n" + (low if stream == "stdout" else "")
        stderr = low if stream == "stderr" else ""
        command = (
            sys.executable,
            "-c",
            f"import sys; sys.stdout.write({stdout!r}); sys.stderr.write({stderr!r})",
        )
        result = await _evaluate_stage1_only(
            MechanicalConfig(
                coverage_command=command,
                test_command=_printing("1 passed") if with_passing_test else None,
            )
        )
        assert result.stage1_result is not None
        assert result.stage1_result.coverage_score is None
        assert result.final_approved is False
        assert result.acceptance_state is AcceptanceState.UNVERIFIED

    @pytest.mark.asyncio
    @pytest.mark.parametrize("with_passing_test", [False, True], ids=["alone", "with-test"])
    @pytest.mark.parametrize("stream", ["stdout", "stderr"])
    @pytest.mark.parametrize(
        "low",
        [
            b"\xffTOTAL 10 8 20%\n",
            b'\x1b[0m{"Action":"output","Package":"p","Output":"TOTAL 10 8 20%\\n"}\n',
            b"\x1b[31mTOTAL 10 8 20%\x1b[0m\n",
            b"\x1b[31mTOTAL 10 0 100%\x1b[0m\n",
        ],
        ids=["invalid-utf8", "ansi-prefix-go-json", "colored-total", "matching-colored-total"],
    )
    async def test_decorated_coverage_is_not_approved(
        self, low: bytes, stream: str, with_passing_test: bool
    ) -> None:
        stdout = b"TOTAL 10 0 100%\n" + (low if stream == "stdout" else b"")
        stderr = low if stream == "stderr" else b""
        command = (
            sys.executable,
            "-c",
            f"import sys; sys.stdout.buffer.write({stdout!r}); sys.stderr.buffer.write({stderr!r})",
        )
        result = await _evaluate_stage1_only(
            MechanicalConfig(
                coverage_command=command,
                test_command=_printing("1 passed") if with_passing_test else None,
            )
        )
        assert result.stage1_result is not None
        assert result.stage1_result.coverage_score is None
        assert result.final_approved is False
        assert result.acceptance_state is AcceptanceState.UNVERIFIED

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "prose",
        [
            "a\u200bb diagnostic",
            "\x08ordinary diagnostic",
            "a\ufffdb diagnostic",
            "\x1b[32m검사 성공 ✓\x1b[0m",
        ],
    )
    async def test_decorated_ordinary_prose_preserves_supported_report(self, prose: str) -> None:
        result = await _evaluate_stage1_only(
            MechanicalConfig(coverage_command=_printing(prose + "\nTOTAL 10 0 100%\n"))
        )
        assert result.final_approved is True

    @pytest.mark.asyncio
    @pytest.mark.parametrize("with_passing_test", [False, True])
    async def test_conflicting_stderr_coverage_is_not_ignored(
        self, with_passing_test: bool
    ) -> None:
        command = (
            sys.executable,
            "-c",
            "import sys; sys.stdout.write('TOTAL 10 0 100%\\n'); "
            "sys.stderr.write('TOTAL 100 85 15%\\n')",
        )
        result = await _evaluate_stage1_only(
            MechanicalConfig(
                coverage_threshold=0.7,
                coverage_command=command,
                test_command=_printing("1 passed") if with_passing_test else None,
            )
        )
        assert result.final_approved is False
        assert result.acceptance_state is AcceptanceState.UNVERIFIED

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("stdout", "stderr", "approved"),
        [
            ("TOTAL 10 0 100%\n", "| **TOTAL** | **4** | **3** | **25%** |\n", False),
            ("TOTAL 10 0 100%\n", "| **TOTAL** | **4** | **3** | **25%** markup |\n", True),
            ("TOTAL 10 0 100%\n", "| **TOTAL** | **4** | **3** | **2** | **25%** |\n", True),
            ("TOTAL 10 0 100%\n", "warning: ordinary diagnostic\n", True),
            ("TOTAL 10 0 100%\n", "TOTAL 10 0 100%\n", True),
            ("nothing\n", "TOTAL 10 0 100%\n", False),
            ("TOTAL 10 0 100%\n", "coverage: 15% of statements\n", False),
        ],
    )
    async def test_stderr_cross_check_preserves_stdout_evidence_contract(
        self, stdout: str, stderr: str, approved: bool
    ) -> None:
        command = (
            sys.executable,
            "-c",
            f"import sys; sys.stdout.write({stdout!r}); sys.stderr.write({stderr!r})",
        )
        result = await _evaluate_stage1_only(
            MechanicalConfig(coverage_threshold=0.7, coverage_command=command)
        )
        assert result.final_approved is approved

    @pytest.mark.asyncio
    @pytest.mark.parametrize("with_passing_test", [False, True], ids=["alone", "with-test"])
    @pytest.mark.parametrize(
        "output", _UNPARSED_COVERAGE_OUTPUTS.values(), ids=list(_UNPARSED_COVERAGE_OUTPUTS)
    )
    async def test_unreadable_coverage_is_not_approved(
        self, output: str, with_passing_test: bool
    ) -> None:
        config = MechanicalConfig(
            coverage_threshold=0.7,
            coverage_command=_printing(output),
            test_command=_printing("1 passed") if with_passing_test else None,
        )

        result = await _evaluate_stage1_only(config)

        stage1 = result.stage1_result
        assert stage1 is not None
        coverage = next(c for c in stage1.checks if c.check_type is CheckType.COVERAGE)
        assert coverage.passed is False
        assert coverage.executed is False
        assert coverage.details["coverage_unparsed"] is True
        assert coverage.details["return_code"] == 0
        assert "coverage_score" not in coverage.details
        assert coverage.message == (
            "Coverage command exited 0 but no coverage figure could be read from its "
            "output; threshold 70.0% not verified"
        )
        assert stage1.coverage_score is None
        assert stage1.passed is False
        assert stage1.disposition is MechanicalDisposition.NO_EVIDENCE
        assert result.final_approved is False
        assert result.acceptance_state is AcceptanceState.UNVERIFIED
        assert result.failure_reason == (
            "Not approved: unverified. No executed verification evidence "
            "(Stage 1 reported failures from no executed check)."
        )
        completed = next(e for e in result.events if e.type == "evaluation.stage1.completed")
        assert completed.data["passed"] is False
        assert completed.data["coverage_score"] is None
        assert {"check_type": "coverage", "passed": False, "message": coverage.message} in (
            completed.data["checks"]
        )

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("output", "approved", "disposition"),
        [
            ("TOTAL   100   85   15%", False, MechanicalDisposition.EXECUTED_FAIL),
            ("Coverage: 15.0%", False, MechanicalDisposition.EXECUTED_FAIL),
            ("TOTAL   100   20   80%", True, MechanicalDisposition.EXECUTED_PASS),
            ("\tCoverage: 80.0% \r\n", True, MechanicalDisposition.EXECUTED_PASS),
            ("TOTAL 100 20 80%\r\nCoverage: 80%\r\n", True, MechanicalDisposition.EXECUTED_PASS),
            ("\tCoverage:\t80% \r\n", True, MechanicalDisposition.EXECUTED_PASS),
            (
                "Required Coverage: 70%\nTOTAL 100 20 80%",
                True,
                MechanicalDisposition.EXECUTED_PASS,
            ),
            (
                "Coverage requirement: 70%\nTOTAL 100 20 80%",
                True,
                MechanicalDisposition.EXECUTED_PASS,
            ),
            ("Coverage must reach 70%\nCoverage: 80%", True, MechanicalDisposition.EXECUTED_PASS),
            ("Coverage report follows\nCoverage: 80%", True, MechanicalDisposition.EXECUTED_PASS),
            ("CoverageThreshold=70%\nCoverage: 80%", True, MechanicalDisposition.EXECUTED_PASS),
        ],
        ids=[
            "pytest-cov-below",
            "coverage-colon-below",
            "pytest-cov-above",
            "crlf",
            "agreeing",
            "whitespace-after-colon",
            "requirement-beside-measurement",
            "requirement-label-beside-measurement",
            "requirement-prose-beside-measurement",
            "report-prose-beside-measurement",
            "different-identifier-beside-measurement",
        ],
    )
    async def test_readable_coverage_still_decides(
        self, output: str, approved: bool, disposition: MechanicalDisposition
    ) -> None:
        config = MechanicalConfig(coverage_threshold=0.7, coverage_command=_printing(output))

        result = await _evaluate_stage1_only(config)

        stage1 = result.stage1_result
        assert stage1 is not None
        coverage = next(c for c in stage1.checks if c.check_type is CheckType.COVERAGE)
        assert coverage.executed is True
        assert coverage.passed is approved
        assert "coverage_unparsed" not in coverage.details
        assert stage1.disposition is disposition
        assert result.final_approved is approved


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "output",
    [
        "no report",
        "Coverage: 70% required",
        "Coverage: unknown",
        "TOTAL 100 20 80%\nCoverage : unknown",
        "TOTAL 100 20 80%\nCoverage 15%",
        "TOTAL 100 20 80%\nCoverage = 15%",
        "TOTAL 100 20 80%\nCoverage .15%",
        "TOTAL 100 20 80%\nCoverage 15pct",
        _UNPARSED_COVERAGE_OUTPUTS["markdown coverage conflicting with TOTAL"],
    ],
)
@pytest.mark.parametrize("return_code", [0, 1])
@pytest.mark.parametrize("failing_test", [False, True])
async def test_disabled_coverage_threshold_preserves_exit_status(
    output: str, return_code: int, failing_test: bool
) -> None:
    config = MechanicalConfig(
        coverage_threshold=0.0,
        coverage_command=(
            sys.executable,
            "-c",
            f"import sys; print({output!r}); sys.exit({return_code})",
        ),
        test_command=(sys.executable, "-c", "assert False, 'feature missing'")
        if failing_test
        else None,
    )
    result = await _evaluate_stage1_only(config)
    stage1 = result.stage1_result
    assert stage1 is not None
    coverage = next(c for c in stage1.checks if c.check_type is CheckType.COVERAGE)
    assert coverage.executed is True
    assert coverage.passed is (return_code == 0)
    assert coverage.details["return_code"] == return_code
    assert "coverage_score" not in coverage.details
    assert stage1.coverage_score is None
    approved = return_code == 0 and not failing_test
    assert stage1.disposition is (
        MechanicalDisposition.EXECUTED_PASS if approved else MechanicalDisposition.EXECUTED_FAIL
    )
    assert result.final_approved is approved
    assert result.acceptance_state is (
        AcceptanceState.APPROVED if approved else AcceptanceState.REJECTED
    )
    completed = next(e for e in result.events if e.type == "evaluation.stage1.completed")
    assert completed.data["passed"] is approved
    assert completed.data["coverage_score"] is None


_JSON_TRANSPORT_OUTPUTS = {
    **{
        f"escaped-prefix-U+{ord(prefix):04X}": ([prefix + "TOTAL 10 8 20%\n"], True, False)
        for prefix in [chr(n) for n in [*range(9), *range(14, 27), 31, 127]]
        + ["\u200b", "\ufeff", "\u00ad", "\u200e", "\u2060", "\ufffd"]
    },
    "split-prefix": (["\u200b", "TOTAL 10 8 20%\n"], True, False),
    "split-token": (["TO", "\x08TAL 10 8 20%\n"], True, False),
    "split-SGR": (["\x1b[3", "1m\u200bTOTAL 10 8 20%\x1b[0m\n"], True, False),
    "second-row": (["ordinary log\n�TOTAL 10 8 20%\n"], True, False),
    "escaped-prose-0": (["ordinary log\n"], True, True),
    "escaped-prose-1": (["검사 성공 ✓\n"], True, True),
    "escaped-prose-2": (["\x08ordinary diagnostic\n"], True, True),
    "escaped-prose-3": (["a\u200bb diagnostic\n"], True, True),
    "escaped-prose-4": (["a�b diagnostic\n"], True, True),
    "escaped-prose-5": (["emoji 👩\u200d💻 log\n"], True, True),
    "escaped-prose-6": (["\x1b[32mTests passed\x1b[0m\n"], True, True),
    "raw-json-prose-U+200D": (["ordinary \u200d diagnostic\n"], False, False),
    "raw-json-prose-U+200F": (["ordinary \u200f diagnostic\n"], False, False),
    "raw-json-prose-U+FFFD": (["ordinary � diagnostic\n"], False, False),
    "supported-high": ([], True, True),
    "decoded-low-TOTAL": (["TOTAL 10 8 20%\n"], True, False),
    "decoded_boundary_total_suffix": (["TOTAL\u200bS 10 8 20%\n"], True, False),
    "decoded_boundary_total_number": (["TOTAL\b10 8 20%\n"], True, False),
    "decoded_boundary_coverage_suffix": (["Coverage\u200babc\n"], True, False),
    "decoded_boundary_go_module": (["ok \u200b 0.1s coverage: 15.0%\n"], True, False),
}


@pytest.mark.asyncio
@pytest.mark.parametrize("with_passing_test", [False, True], ids=["alone", "with-test"])
@pytest.mark.parametrize("stream", ["stdout", "stderr"])
@pytest.mark.parametrize(
    ("payload", "approved"),
    [
        pytest.param(
            "".join(
                json.dumps({"Action": "output", "Package": "p", "Output": text}, ensure_ascii=ascii)
                + "\n"
                for text in texts
            ),
            approved,
            id=name,
        )
        for name, (texts, ascii, approved) in _JSON_TRANSPORT_OUTPUTS.items()
    ],
)
async def test_json_transport_coverage_evidence(
    payload: str, approved: bool, stream: str, with_passing_test: bool
) -> None:
    """Decoded decoration never hides a TOTAL; ordinary escaped prose remains usable."""
    stdout = "TOTAL 10 0 100%\n" + (payload if stream == "stdout" else "")
    stderr = payload if stream == "stderr" else ""
    command = (
        sys.executable,
        "-c",
        f"import sys;sys.stdout.write({stdout!r});sys.stderr.write({stderr!r})",
    )
    result = await _evaluate_stage1_only(
        MechanicalConfig(
            coverage_threshold=0.7,
            coverage_command=command,
            test_command=_printing("1 passed") if with_passing_test else None,
        )
    )
    stage1 = result.stage1_result
    assert stage1 is not None
    assert stage1.coverage_score == (1.0 if approved else None)
    assert stage1.passed is approved
    assert result.final_approved is approved
    assert result.acceptance_state is (
        AcceptanceState.APPROVED if approved else AcceptanceState.UNVERIFIED
    )
    coverage = next(c for c in stage1.checks if c.check_type is CheckType.COVERAGE)
    assert coverage.executed is approved
    if not approved:
        assert coverage.details["coverage_unparsed"] is True


_SALES = "| Item | Sales | Cost | Margin |\n| --- | ---: | ---: | ---: |\n"
_SALES_ROW = "| A | 4 | 3 | 25% |\n"
_BOLD_TOTAL = "| **TOTAL** | **4** | **3** | **25%** |"
_COVER = "| Name | Stmts | Miss | Cover |\n| --- | ---: | ---: | ---: |\n"


@pytest.mark.parametrize(
    "table",
    [
        _SALES + _BOLD_TOTAL,
        (_SALES + _BOLD_TOTAL).replace(" ", "\t"),
        "| 항목 | 매출 | 비용 | 이익률 |\n|---|---|---|---|\n" + _SALES_ROW + _BOLD_TOTAL,
        _SALES.replace("Sales | Cost", "Cost | Sales") + _BOLD_TOTAL,
        "\n".join(
            json.dumps({"Action": "output", "Package": "p", "Output": part})
            for part in (_SALES + "| **TO", _BOLD_TOTAL[6:])
        ),
    ],
)
@pytest.mark.asyncio
async def test_sales_table_does_not_supply_or_veto_coverage(table: str) -> None:
    assert parse_coverage_from_output(table) is None
    assert parse_coverage_from_output("TOTAL 4 3 25%\n" + table) == 0.25
    result = await _evaluate_stage1_only(
        MechanicalConfig(coverage_command=_printing("TOTAL 1 0 100%\n" + table))
    )
    assert result.final_approved
    assert result.stage1_result is not None
    assert result.stage1_result.coverage_score == 1.0


@pytest.mark.parametrize(
    "prefix",
    [
        _COVER,
        _SALES + _SALES_ROW + "\n",
        _SALES + _SALES_ROW + "end\n",
        _SALES + _SALES_ROW + "## Next\n",
        _SALES + _SALES_ROW + "| fewer | cells |\n",
        _SALES + _SALES_ROW + _COVER,
        _COVER + _BOLD_TOTAL + "\n" + _SALES,
        _SALES + _BOLD_TOTAL + "\n",
        _SALES + "| 합계 | 4 | 3 | 25% |\n",
        _SALES + "| TOTAL | 4 | 3 | 25% |\n",
        _SALES.replace("---:", "x", 1),
        _SALES.replace("Sales", "Stmts"),
        "~~~md\n" + _SALES,
        "```\n" + _SALES,
    ],
)
def test_markdown_total_outside_sales_rows_still_vetoes(prefix: str) -> None:
    assert parse_coverage_from_output("TOTAL 1 0 100%\n" + prefix + _BOLD_TOTAL) is None


@pytest.mark.asyncio
@pytest.mark.parametrize("wrapped", [False, True])
async def test_sales_table_cannot_continue_on_stderr(wrapped: bool) -> None:
    header, total = _SALES + _SALES_ROW, _BOLD_TOTAL
    if wrapped:
        header, total = (
            json.dumps({"Action": "output", "Package": "p", "Output": part})
            for part in (header, total)
        )
    stdout = "TOTAL 1 0 100%\n" + header.rstrip()
    command = (
        sys.executable,
        "-c",
        f"import sys; sys.stdout.write({stdout!r}); sys.stderr.write({total!r})",
    )
    result = await _evaluate_stage1_only(MechanicalConfig(coverage_command=command))
    assert result.acceptance_state is AcceptanceState.UNVERIFIED


_PASSING = "TOTAL 1 0 100%\n"
_X1 = "| Region | Revenue | Cost | Margin % |\n| --- | ---: | ---: | ---: |\n"


def _event(text: str, test: str = "A", package: str = "p") -> str:
    return json.dumps({"Action": "output", "Package": package, "Test": test, "Output": text})


def _sales_body(suffix: str) -> str:
    return f"| East | 4{suffix} | 3{suffix} | 25% |\n"


@pytest.mark.parametrize("suffix", ["", ".00"], ids=["integer", "decimal"])
@pytest.mark.parametrize("variant", ["item", "region", "tabs", "crlf", "mixed", "multi", "json"])
@pytest.mark.asyncio
async def test_sales_amount_pairs(suffix: str, variant: str) -> None:
    header = _X1 if variant == "region" else _SALES
    body = _sales_body(suffix)
    if variant == "mixed":
        body = body.replace("3.00", "3")
    if variant == "multi":
        body += "| West | 0 | 0 | 0% |\n"
    table = header + body + _BOLD_TOTAL
    if variant == "tabs":
        table = table.replace(" ", "\t")
    if variant == "crlf":
        table = table.replace("\n", "\r\n")
    if variant == "json":
        table = _event(table[:-12]) + "\n" + _event(table[-12:])
    result = await _evaluate_stage1_only(
        MechanicalConfig(coverage_command=_printing(_PASSING + table))
    )
    assert parse_coverage_from_output(table) is None
    assert parse_coverage_from_output("TOTAL 4 3 25%\n" + table) == 0.25
    assert result.stage1_result is not None
    assert result.stage1_result.coverage_score == 1.0
    assert result.final_approved


@pytest.mark.parametrize("sales", ["4", "4.0", "4.00"])
@pytest.mark.parametrize("cost", ["3", "3.0", "3.00"])
def test_sales_amount_invariance(sales: str, cost: str) -> None:
    table = _SALES + f"| East | {sales} | {cost} | 25% |\n" + _BOLD_TOTAL
    for score in (0, 25, 69, 70, 100):
        plain = f"Coverage: {score}%"
        for output in (plain + "\n" + table, table + "\n" + plain):
            assert parse_coverage_from_output(output) == score / 100


@pytest.mark.parametrize(
    "amount", ["+4", "-4", "4,00", "4,000", ".4", "4.", "4.01", "4.000", "4e0", "４.00", "5.00"]
)
def test_sales_amount_uncertain(amount: str) -> None:
    body = _sales_body(".00").replace("4.00", amount)
    assert parse_coverage_from_output(_PASSING + _SALES + body + _BOLD_TOTAL) is None


def _sales_boundaries(suffix: str) -> dict[str, tuple[str, str]]:
    start = _SALES + _sales_body(suffix)
    end = _BOLD_TOTAL
    table = start + end + "\n"
    wrapped = _event(start) + "\n"
    return {
        "blank": (start + "\n" + end, ""),
        "heading": (start + "## Report\n" + end, ""),
        "adjacent": (start + _COVER + end, ""),
        "before": (_COVER + end + "\n" + table, ""),
        "after": (table + _COVER + end, ""),
        "standalone": (table + end, ""),
        "branch": (start + end.replace("**25%", "**2** | **1** | **25%"), ""),
        "decorated": (start + "\x1b[31m" + end, ""),
        "plain": (table + "TOTAL 4 3 25%", ""),
        "stderr": (start.rstrip(), end),
        "json-stderr": (wrapped.rstrip(), _event(end)),
        "package": (wrapped + _event(end, package="q"), ""),
        "test": (wrapped + _event(end, test="B"), ""),
        "lifecycle": (wrapped + '{"Action":"pass","Package":"p"}\n' + _event(end), ""),
        "log": (wrapped + "next report\n" + _event(end), ""),
        "json-blank": (wrapped + "\n" + _event(end), ""),
        "json-adjacent": (_event(start + _COVER + end), ""),
        "json-fragment": (_event(table + end[:6]) + "\n" + _event(end[6:]), ""),
        "json-no-newline": (_event(start.rstrip()), _event(end)),
        "json-plain": (wrapped + _event("TOTAL 4 3 25%"), ""),
        "stderr-report": (table, _COVER + end),
    }


@pytest.mark.parametrize("suffix", ["", ".00"], ids=["integer", "decimal"])
@pytest.mark.parametrize("case", _sales_boundaries(""))
@pytest.mark.asyncio
async def test_sales_boundaries(suffix: str, case: str) -> None:
    stdout, stderr = _sales_boundaries(suffix)[case]
    command = (
        sys.executable,
        "-c",
        f"import sys; sys.stdout.write({_PASSING + stdout!r}); sys.stderr.write({stderr!r})",
    )
    result = await _evaluate_stage1_only(MechanicalConfig(coverage_command=command))
    assert result.acceptance_state is AcceptanceState.UNVERIFIED


@pytest.mark.parametrize("suffix", ["", ".00"], ids=["integer", "decimal"])
@pytest.mark.parametrize("mixed", [False, True])
@pytest.mark.asyncio
async def test_sales_real_reports(tmp_path: Path, suffix: str, mixed: bool) -> None:
    pytest.importorskip("coverage")
    (tmp_path / "high.py").write_text("x = 1\n")
    (tmp_path / "low.py").write_text("if __name__ == '__main__':\n    x=1\n    y=2\n    z=3\n")
    table = _X1 + _sales_body(suffix) + _BOLD_TOTAL
    script = f"""
import os, coverage
os.chdir({str(tmp_path)!r})
cov = coverage.Coverage(config_file=False, data_file=None)
cov.start()
import high
cov.stop()
cov.report(morfs=['high.py'])
print({table!r})
if {mixed!r}:
    cov.start()
    import low
    cov.stop()
    assert cov.report(morfs=['low.py'], output_format='markdown') == 25
"""
    cmd = (sys.executable, "-c", script)
    output = subprocess.check_output(cmd, text=True)
    assert "100%" in output
    if mixed:
        assert "**25%**" in output.split(table)[1]
    result = await _evaluate_stage1_only(MechanicalConfig(coverage_command=cmd))
    assert result.final_approved is (not mixed)
    assert parse_coverage_from_output(output) == (None if mixed else 1.0)


@pytest.mark.parametrize("margin", ["0%", "25.00%", "100%"])
def test_sales_decimal_unrelated_margin(margin: str) -> None:
    total = _BOLD_TOTAL.replace("25%", margin)
    assert parse_coverage_from_output(_PASSING + _SALES + _sales_body(".00") + total) is None


@pytest.mark.parametrize("separator", ["\f", "\v", "\r", "\u2028"])
def test_sales_page_break(separator: str) -> None:
    prefix = _SALES + _sales_body(".00").rstrip() + separator
    assert parse_coverage_from_output(_PASSING + prefix + _BOLD_TOTAL) is None


def test_sales_json_fragment_across_tests() -> None:
    table = _SALES + _sales_body(".00") + _BOLD_TOTAL
    for cut in range(1, len(table)):
        left = _PASSING + _event(table[:cut]) + "\n"
        assert parse_coverage_from_output(left + _event(table[cut:])) == 1.0
        assert parse_coverage_from_output(left + _event(table[cut:], test="B")) is None
