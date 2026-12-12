"""Linux-only test wrapper. Dependencies and git objects must already exist."""

import ctypes as c
import errno
from pathlib import Path
import subprocess
import sys
import tempfile

lib = c.CDLL("libseccomp.so.2")
lib.seccomp_init.restype = c.c_void_p
ctx = c.c_void_p(lib.seccomp_init(0x7FFF0000))
if not ctx:
    raise RuntimeError("seccomp unavailable")
for syscall in (b"connect", b"socket"):
    nr = lib.seccomp_syscall_resolve_name(syscall)
    if nr < 0 or lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0):
        raise RuntimeError(syscall)
if lib.seccomp_load(ctx):
    raise RuntimeError("seccomp failed")
with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    for cli in ("codex", "claude", "opencode", "gemini", "openai"):
        path = root / cli
        path.write_text('#!/bin/sh\necho "$0" >> "$BLOCK_LOG"\nexit 126\n')
        path.chmod(0o700)
    log = root / "blocked"
    env = {
        "HOME": tmp,
        "PATH": f"{tmp}:{Path(sys.executable).parent}:/usr/bin:/bin",
        "BLOCK_LOG": str(log),
        "PYTHONDONTWRITEBYTECODE": "1",
        "LANG": "C.UTF-8",
    }
    result = subprocess.run(sys.argv[1:], env=env, check=False)
    if log.exists():
        raise RuntimeError(log.read_text())
    sys.exit(result.returncode)
