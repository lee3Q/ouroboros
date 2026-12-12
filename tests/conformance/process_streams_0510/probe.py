"""Linux offline regression probe. Run as a standalone process with python -I."""

import asyncio
import ctypes
import errno
import os
from pathlib import Path
import resource
import signal
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]


def isolate(home, allowed, adjacent):
    os.environ.clear()
    os.environ.update(HOME=str(home), PATH=str(home), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    for name in ("codex", "claude", "opencode", "gemini", "copilot"):
        stub = home / name
        stub.write_text("#!/bin/sh\nexit 126\n")
        stub.chmod(0o700)

    def guard(event, args):
        if event == "subprocess.Popen":
            executable, argv = args[:2]
            if executable in allowed and argv[1] == "exec":
                return
            if executable == sys.executable and argv[1] == "-c" and adjacent:
                return
            raise PermissionError(f"blocked executable: {executable}")
        if event in {"os.system", "os.exec", "os.posix_spawn", "socket.connect"}:
            raise PermissionError(event)

    sys.addaudithook(guard)
    # Deny socket() in this process and all descendants. asyncio uses socketpair().
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    ctx = ctypes.c_void_p(lib.seccomp_init(0x7FFF0000))
    if not ctx:
        raise RuntimeError("seccomp_init")
    for call in (b"socket", b"connect"):
        nr = lib.seccomp_syscall_resolve_name(call)
        if nr < 0 or lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0):
            raise RuntimeError(call)
    if lib.seccomp_load(ctx):
        raise RuntimeError("seccomp_load")
    lib.seccomp_release(ctx)
    resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    resource.setrlimit(resource.RLIMIT_CPU, (15, 15))
    signal.alarm(30)
    sys.path.insert(0, str(ROOT / "src"))


async def exercise(home, allowed):
    from ouroboros.providers.base import CompletionConfig, Message, MessageRole
    from ouroboros.providers.codex_cli_adapter import CodexCliLLMAdapter

    peers = {}

    async def run(name):
        cwd = home / name
        cwd.mkdir()
        exe = cwd / "synthetic"
        exe.write_text(f"#!{sys.executable} -I\n" + (HERE / "child.py").read_text())
        exe.chmod(0o700)
        allowed.add(str(exe))
        os.mkfifo(cwd / "ack")
        fd = os.open(cwd / "ack", os.O_RDWR | os.O_NONBLOCK)
        events = []

        def observe(kind, text):
            events.append((kind, text))
            if text == name + "/ready":
                if name in {"nonzero", "timeout"}:
                    peers[name] = fd
                    if len(peers) == 2:
                        for peer in peers.values():
                            os.write(peer, b"R")
                else:
                    os.write(fd, b"R")
            if text == name + "/split":
                os.write(fd, b"S")

        adapter = CodexCliLLMAdapter(
            cli_path=exe, cwd=cwd, timeout=2, max_retries=1, on_message=observe
        )
        prompt = "prompt-" + name + ("p" * 262144 if name in {"duplex", "early"} else "")
        try:
            result = await asyncio.wait_for(
                adapter.complete(
                    [Message(role=MessageRole.USER, content=prompt)],
                    CompletionConfig(model="default"),
                ),
                10,
            )
        finally:
            os.close(fd)
        started = (cwd / "started").read_text()
        pid, capacities = started.split(" ", 1)
        assert not Path("/proc", pid).exists()
        print(
            name,
            capacities,
            "written",
            (cwd / "written").exists(),
            "events",
            len(events),
            "timeout",
            result.is_err and result.error.details.get("timed_out", False),
            flush=True,
        )
        if name == "early":
            assert result.is_err and result.error.details["returncode"] == 29
            assert result.error.details["stderr"] == "early/끝" and not events
            return
        assert (cwd / "written").exists()
        marker = name + "/result/🌱"
        expected = [f"{name}/{i}/" + "x" * 8192 for i in range(24)]
        expected.extend([name + "/ready", name + "/split", marker])
        assert events == [("thinking", s) for s in expected]
        if name == "timeout":
            assert (cwd / "blocked").exists() and result.is_err
            assert result.error.details["timed_out"]
            assert result.error.details["partial_content"] == marker
            assert result.error.details["returncode"] == -signal.SIGTERM
        elif name == "nonzero":
            assert result.is_err and result.error.details["returncode"] == 23
            assert result.error.message == marker
            diagnostic = [f"{name}/{i}/" + "y" * 8192 for i in range(24)]
            assert result.error.details["stderr"] == "\n".join([*diagnostic, "끝"])
        else:
            assert result.is_ok and result.value.content == marker
            assert result.value.raw_response["returncode"] == 0

    if sys.argv[1:] == ["--early-only"]:
        await run("early")
        return
    await run("control")
    await asyncio.gather(run("nonzero"), run("timeout"))
    await run("duplex")
    await run("early")


if __name__ == "__main__":
    if not __debug__ or not sys.flags.isolated:
        raise SystemExit("use python -I with assertions enabled")
    with tempfile.TemporaryDirectory() as directory:
        home = Path(directory)
        allowed = set()
        adjacent = sys.argv[1:] == ["--adjacent"]
        isolate(home, allowed, adjacent)
        if adjacent:
            import pytest

            raise SystemExit(
                pytest.main(
                    [
                        "-q",
                        "-p",
                        "pytest_asyncio.plugin",
                        "--disable-warnings",
                        "tests/unit/providers/test_codex_cli_adapter.py",
                        "tests/unit/evaluation/test_mechanical.py",
                        "-k",
                        "TestStreamDrainLifecycle or streams_events_incrementally or "
                        "collect_stream_lines_rejects or stderr_capture_overflows or "
                        "default_timeout_bounds_wait or nonzero_exit or complete_success_reads_output_file or "
                        "complete_emits_debug_callbacks or "
                        "conflicting_stderr_coverage or readable_coverage_still_decides",
                    ]
                )
            )
        asyncio.run(exercise(home, allowed))
        print("PASS")
