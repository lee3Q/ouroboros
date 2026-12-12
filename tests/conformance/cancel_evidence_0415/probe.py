"""Linux only. Run in a fresh interpreter per source tree."""

import asyncio
import ctypes
import os
from pathlib import Path
import select
import signal
import socket
import sys
import tempfile

from ouroboros.evaluation.mechanical import MechanicalConfig
from ouroboros.evaluation.models import EvaluationContext
from ouroboros.evaluation.pipeline import EvaluationPipeline, PipelineConfig

REV = sys.argv[1]
FIXTURE = str(Path(__file__).with_name("fixture.py").resolve())
FAIL = "Stage 1 failed: coverage"
MISSING = (
    "Not approved: unverified. No executed verification evidence "
    "(Stage 1 reported failures from no executed check)."
)
UNREAD = (
    "Coverage command exited 0 but no coverage figure could be read "
    "from its output; threshold 70.0% not verified"
)
PASS = ("executed_pass", True, 1.0, "approved", "Check coverage passed", None)
UNKNOWN = ("no_evidence", False, None, "unverified", UNREAD, MISSING)
TIMEOUT = ("executed_fail", True, None, "rejected", "Check coverage timed out after 1s", FAIL)
LOW = ("executed_fail", True, 0.25, "rejected", "Coverage 25.0% below threshold 70.0%", FAIL)


def verify(result, expected):
    assert result.is_ok, result
    evaluation = result.value
    stage = evaluation.stage1_result
    (check,) = (c for c in stage.checks if c.check_type == "coverage")
    actual = (
        stage.disposition.value,
        check.executed,
        stage.coverage_score,
        evaluation.acceptance_state.value,
        check.message,
        evaluation.failure_reason,
    )
    print(REV, actual, flush=True)
    assert actual == expected, (actual, expected)
    approved = expected == PASS
    assert evaluation.final_approved is approved and check.passed is approved
    assert check.details.get("coverage_score") == expected[2]
    event = evaluation.events[-1]
    assert event.type == "evaluation.pipeline.completed"
    assert event.data["final_approved"] is approved
    assert event.data["acceptance_state"] == expected[3]
    assert event.data["failure_reason"] == expected[5]


def live(fd):
    return not select.select([fd], [], [], 0)[0]


async def probe(mode, report, markers, expected):
    loop = asyncio.get_running_loop()
    with (
        tempfile.TemporaryDirectory() as folder,
        socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as server,
    ):
        address = folder + "/control"
        server.bind(address)
        server.listen()
        server.setblocking(False)
        config = MechanicalConfig(
            coverage_command=(sys.executable, "-I", FIXTURE, address, report),
            working_dir=Path(folder),
            timeout_seconds=1 if mode == "timeout" else 8,
        )
        pipeline = EvaluationPipeline(
            None,
            PipelineConfig(
                mechanical=config,
                stage2_enabled=False,
                stage3_enabled=False,
            ),
        )
        task = asyncio.create_task(pipeline.evaluate(EvaluationContext("probe", "seed", "ac", "x")))
        handles = []
        try:
            conn, _ = await loop.sock_accept(server)
            with conn:
                conn.setblocking(False)
                for i, marker in enumerate(markers):
                    if i:
                        await loop.sock_sendall(conn, b"+")
                    packet = await loop.sock_recv(conn, 512)
                    pid, child, row = packet.decode().split(" ", 2)
                    assert row.endswith(marker), row
                    observed = (Path(folder) / "signals").read_text().splitlines()
                    assert len(observed) == i + 1 and observed[-1] == row
                    if not handles:
                        leader, worker = int(pid), int(child)
                        assert os.getpgid(leader) == os.getpgid(worker) == leader
                        handles.extend(os.pidfd_open(p) for p in (leader, worker))
                assert all(map(live, handles))
                print(REV, mode, report, marker, end=" ", flush=True)
                if mode == "exit":
                    await loop.sock_sendall(conn, b"+")
                if mode in ("cancel", "repeat"):
                    assert task.cancel()
                    if mode == "repeat":
                        loop.call_soon(task.cancel)
                    try:
                        await task
                    except asyncio.CancelledError:
                        assert task.cancelled()
                        assert task.cancelling() == (2 if mode == "repeat" else 1)
                        print("CancelledError", end=" ")
                    else:
                        raise AssertionError("cancellation returned a verdict")
                else:
                    result = await task
                alive = tuple(map(live, handles))
                print("live at return", alive, flush=True)
                assert not any(alive), alive
                assert (Path(folder) / "signals").read_text().splitlines() == observed
                assert not Path(f"/proc/{leader}").exists(), "unreaped leader"
                if expected:
                    verify(result, expected)
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            for fd in handles:
                if live(fd):
                    signal.pidfd_send_signal(fd, signal.SIGKILL)
                os.close(fd)
            if len(handles) == 2:
                # Collect an adopted orphan only after inspecting product cleanup.
                try:
                    _, status = os.waitpid(worker, 0)
                except ChildProcessError:
                    assert not Path(f"/proc/{worker}").exists()
                else:
                    assert os.waitstatus_to_exitcode(status) == -signal.SIGKILL


async def main():
    # PR_SET_CHILD_SUBREAPER, confined to this interpreter.
    assert ctypes.CDLL(None).prctl(36, 1, 0, 0, 0) == 0
    mixed = ["100%", "**25%** |", "before-exit"]
    for mode in ("cancel", "timeout", "repeat"):
        for end in range(1, 4):
            await probe(mode, "mixed", mixed[:end], TIMEOUT if mode == "timeout" else None)
    await probe("exit", "high", ["100%", "before-exit"], PASS)
    await probe("exit", "low", ["25%", "before-exit"], LOW)
    await probe("exit", "mixed", mixed, PASS if REV in ("main", "3137") else UNKNOWN)
    await probe("exit", "integer", mixed, UNKNOWN if REV == "14" else PASS)
    await probe("exit", "decimal", mixed, UNKNOWN if REV in ("14", "C4") else PASS)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("assertions must be enabled")
    asyncio.run(asyncio.wait_for(main(), 40))
