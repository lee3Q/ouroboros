"""Launch a Python check with a disposable home, CLI traps and inherited Linux socket filter."""

import ctypes as c
import errno
import os
from pathlib import Path
import runpy
import sys
import tempfile

if not __debug__:
    raise RuntimeError("Checks require assertions")
root = Path.cwd()
target = Path(sys.argv[1]).resolve()
lib = c.CDLL("libseccomp.so.2")
lib.seccomp_init.restype = c.c_void_p
ctx = c.c_void_p(lib.seccomp_init(0x7FFF0000))  # SCMP_ACT_ALLOW
assert ctx.value


class Comparison(c.Structure):
    _fields_ = [("arg", c.c_uint), ("op", c.c_int), ("a", c.c_uint64), ("b", c.c_uint64)]


# Deny socket domains other than AF_UNIX. asyncio needs local wakeups.
rule = Comparison(0, 1, 1, 0)  # SCMP_CMP_NE
nr = lib.seccomp_syscall_resolve_name(b"socket")
assert nr >= 0 and lib.seccomp_rule_add_array(ctx, 0x50000 | errno.EPERM, nr, 1, c.byref(rule)) == 0
assert lib.seccomp_load(ctx) == 0
lib.seccomp_release(ctx)

with tempfile.TemporaryDirectory() as home:
    marker = Path(home, "attempts")
    Path(home, "git").symlink_to("/usr/bin/git")
    for name in ("codex", "claude", "ooo", "copilot", "gemini"):
        cli = Path(home, name)
        cli.write_text(f"#!/bin/sh\necho CLI >>'{marker}'\nexit 126\n")
        cli.chmod(0o700)
    os.environ.clear()
    os.environ.update(
        T3_OFFLINE="1",
        HOME=home,
        PATH=home,
        PYTHONPATH=str(root / "src"),
        DO_NOT_TRACK="1",
        PYTHONDONTWRITEBYTECODE="1",
    )
    sys.path.insert(0, os.environ["PYTHONPATH"])
    sys.argv = sys.argv[1:]

    def audit(event, args):
        if event in {
            "os.system",
            "os.exec",
            "os.posix_spawn",
            "socket.connect",
            "socket.sendto",
            "socket.getaddrinfo",
        } or (
            event == "subprocess.Popen"
            and args[0] != sys.executable
            and args[1] != ["git", "rev-parse", "--git-common-dir"]
        ):
            marker.touch()
            raise RuntimeError(event)

    sys.addaudithook(audit)
    try:
        runpy.run_path(str(target), run_name="__main__")
    finally:
        assert not marker.exists(), "blocked attempt"
