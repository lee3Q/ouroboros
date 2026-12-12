#!/usr/bin/env bash
# From the checkout root on Linux with libseccomp and a synced .venv.
# Pass the parent src directory as argument 1 for the historical control.
set -eu
scratch=$(mktemp -d)
trap 'rm -rf -- "$scratch"' EXIT
for cli in claude codex; do
    printf '#!/bin/sh\nexit 126\n' > "$scratch/$cli"
    chmod +x "$scratch/$cli"
done
source_dir=${1:-"$PWD/src"}
shift "$(( $# > 0 ? 1 : 0 ))"
env -i HOME="$scratch" PATH="$scratch:$PWD/.venv/bin:/usr/bin:/bin" \
    PYTHONPATH="$source_dir" PYTHONDONTWRITEBYTECODE=1 \
    .venv/bin/python - tests/unit/providers/test_claude_query_accounting.py "$@" <<'PY'
import ctypes as c
import errno
import os
from pathlib import Path
import socket
import sys

# Refuse to run if the kernel filter or either negative control fails.
lib = c.CDLL("libseccomp.so.2")
lib.seccomp_init.restype = c.c_void_p
ctx = c.c_void_p(lib.seccomp_init(0x7fff0000))  # SCMP_ACT_ALLOW
if not ctx:
    raise SystemExit("seccomp_init failed")
for name in (b"execve", b"execveat", b"connect", b"sendto", b"sendmsg", b"io_uring_setup"):
    nr = lib.seccomp_syscall_resolve_name(name)
    if nr < 0 or lib.seccomp_rule_add(ctx, 0x50000 | errno.EPERM, nr, 0):
        raise SystemExit(f"cannot block {name}")
if lib.seccomp_load(ctx):
    raise SystemExit("seccomp_load failed")
with socket.socket() as probe:
    if probe.connect_ex(("127.0.0.1", 1)) != errno.EPERM:
        raise SystemExit("connect allowed")
try:
    os.execv("/bin/false", ["false"])
except PermissionError:
    pass

blocked = []
def audit(event, args):
    if event in {"subprocess.Popen", "os.exec", "os.system", "os.posix_spawn",
                 "socket.connect", "socket.sendto"}:
        # Project setup may probe Git. Always deny it too.
        blocked.append("git" if event == "subprocess.Popen" and args[0] == "git" else event)
        raise PermissionError(event)

sys.addaudithook(audit)
import pytest
import ouroboros
from importlib.metadata import version

if version("claude-agent-sdk") != "0.2.176":
    raise SystemExit("check SDK contract before changing the pin")
if not Path(ouroboros.__file__).resolve().is_relative_to(Path(os.environ["PYTHONPATH"]).resolve()):
    raise SystemExit("unexpected product source")
print("Product source", ouroboros.__file__)
code = pytest.main(["-q", "--tb=short", *sys.argv[1:]])
print("Denied attempts", blocked)
sys.exit(code or int(bool(set(blocked) - {"git"})))
PY
