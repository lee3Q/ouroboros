"""Linux only. Run the test interpreter with inherited syscall restrictions."""

import ctypes as c
import os
from pathlib import Path
import socket
import sys
import tempfile

s = c.CDLL("libseccomp.so.2")
s.seccomp_init.restype = c.c_void_p
ctx = c.c_void_p(s.seccomp_init(0x7FFF0000))
if not ctx:
    raise RuntimeError("seccomp")
for name in (b"socket", b"connect", b"io_uring_setup"):
    nr = s.seccomp_syscall_resolve_name(name)
    if nr < 0 or s.seccomp_rule_add(ctx, 0x50001, nr, 0):
        raise RuntimeError(name)
if s.seccomp_load(ctx):
    raise RuntimeError("seccomp load")
try:
    socket.socket()
except PermissionError:
    pass
else:
    raise RuntimeError("socket allowed")
# asyncio uses socketpair, stdio uses pipes
root = Path(tempfile.mkdtemp())
for name in ("claude", "codex", "gemini", "opencode", "ollama"):
    p = root / name
    p.write_text(f'#!/bin/sh\necho blocked >> "{root}/attempts"\nexit 126\n')
    p.chmod(0o755)
env = dict(
    HOME=str(root),
    PATH=f"{root}:{Path(sys.executable).parent}:/usr/bin:/bin",
    I3_LOG=str(root / "attempts"),
    PYTHONPATH=str(Path.cwd() / "src") + ":" + str(Path.cwd()),
    PYTHONDONTWRITEBYTECODE="1",
    LANG="C.UTF-8",
    LITELLM_LOCAL_MODEL_COST_MAP="True",
)
print("socket denied, CLI attempt log", env["I3_LOG"], flush=True)
import subprocess

result = subprocess.run([sys.executable, *sys.argv[1:]], env=env)
if Path(env["I3_LOG"]).exists():
    raise RuntimeError("provider CLI attempted")
print("CLI attempts 0", flush=True)
sys.exit(result.returncode)
