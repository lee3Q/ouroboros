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
for name in ("claude", "codex", "gemini", "opencode", "ollama", "copilot", "kiro-cli", "goose", "grok", "pi", "hermes"):
    p = root / name
    p.write_text(f'#!/bin/sh\ncase "$1" in --version|-V|version) mode=version;; *) mode=other;; esac\necho blocked {name} $mode "$PYTEST_CURRENT_TEST" >> "{root}/attempts"\nexit 126\n')
    p.chmod(0o755)
env = dict(
    HOME=str(root),
    PATH=f"{root}:{Path(sys.executable).parent}:/usr/bin:/bin",
    BLOCK_LOG=str(root / "attempts"),
    PYTHONPATH=str(Path.cwd() / "src") + ":" + str(Path.cwd()),
    PYTHONDONTWRITEBYTECODE="1",
    LANG="C.UTF-8",
    LITELLM_LOCAL_MODEL_COST_MAP="True",
)
print("socket denied, CLI attempt log", env["BLOCK_LOG"], flush=True)
import subprocess

if not __debug__: raise SystemExit("assertions required")
for name in ["codex","claude"]:
    assert subprocess.run([name],env=env).returncode == 126
log=Path(env["BLOCK_LOG"])
assert log.read_text().count("blocked")==2
probe="""
import socket, os, sys
assert not any(k.endswith(('API_KEY','TOKEN')) for k in os.environ)
for family in (socket.AF_INET,socket.AF_INET6,socket.AF_UNIX):
    try: socket.socket(family)
    except PermissionError: continue
    raise RuntimeError("socket opened")
a,b=socket.socketpair()
try: a.connect('/nonexistent')
except PermissionError: pass
else: raise RuntimeError("connect allowed")
"""
subprocess.run([sys.executable,"-c",probe],env=env,check=True)
print("CLI stubs and inherited socket/connect denial verified",flush=True)
result=subprocess.run([sys.executable,*sys.argv[1:]],env=env)
for line in log.read_text().splitlines()[2:]:
    if not line.startswith("blocked codex version ") or "test_production_registry_keys_equal_definition_names[codex-runtime]" not in line:
        raise SystemExit("unexpected CLI stub hit")
    print("blocked registry version check")
print("post-probe stub hits",log.read_text().count("blocked")-2)
sys.exit(result.returncode)
