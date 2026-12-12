"""Linux process-tree guard. Run only after fetching objects and dependencies."""

import ctypes as c
import errno
from pathlib import Path
import socket
import subprocess as sp
import sys
import tempfile

if not __debug__:
    raise RuntimeError("Assertions required")
lib = c.CDLL("libseccomp.so.2")
lib.seccomp_init.restype = c.c_void_p
ctx = c.c_void_p(lib.seccomp_init(0x7FFF0000))
assert ctx
for name in (b"connect", b"io_uring_setup"):
    nr = lib.seccomp_syscall_resolve_name(name)
    assert nr >= 0 and lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0) == 0


class Filter(c.Structure):
    _fields_ = [("arg", c.c_uint), ("op", c.c_uint), ("a", c.c_uint64), ("b", c.c_uint64)]


for name in (b"socket", b"socketpair"):
    nr = lib.seccomp_syscall_resolve_name(name)
    assert (
        nr >= 0
        and lib.seccomp_rule_add_array(
            ctx, 0x50000 | errno.EPERM, nr, 1, c.byref(Filter(0, 1, socket.AF_UNIX, 0))
        )
        == 0
    )
assert lib.seccomp_load(ctx) == 0
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    log = root / "attempt"
    env = dict(
        I1_OFFLINE="1",
        OUROBOROS_DASHBOARD="0",
        HOME=temp,
        TMPDIR=temp,
        PATH=f"{root}:{Path(sys.executable).parent}:/usr/bin:/bin",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONHASHSEED="0",
        GIT_ALLOW_PROTOCOL="file",
    )
    for name in ("codex", "claude", "copilot", "opencode", "gemini", "ollama", "openai"):
        stub = root / name
        stub.write_text(f"#!/bin/sh\necho {name} >> '{log}'\nexit 97\n")
        stub.chmod(0o700)
        assert sp.run([name], env=env).returncode == 97
    log.unlink()
    sp.run(
        [
            sys.executable,
            "-c",
            """
import socket, errno
for family, addr in [(socket.AF_INET,('192.0.2.1',443)),(socket.AF_INET6,('2001:db8::1',443))]:
    for kind in (socket.SOCK_STREAM, socket.SOCK_DGRAM):
        try: socket.socket(family,kind)
        except PermissionError: pass
        else: raise AssertionError
""",
        ],
        env=env,
        check=True,
    )
    print("preflight OK: CLI stubs, child TCP/UDP denied", flush=True)
    rc = sp.run(
        [sys.executable, Path(__file__).with_name("replay.py"), *sys.argv[1:]], env=env
    ).returncode
    assert not log.exists(), log.read_text()
    print("unexpected CLI stub calls: 0")
    sys.exit(rc)
