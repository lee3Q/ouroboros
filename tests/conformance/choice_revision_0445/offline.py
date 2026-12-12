"""Run Python probes on Linux in a clean environment with inherited syscall limits."""

import ctypes
import errno
from pathlib import Path
import subprocess
import sys
import tempfile


def restrict():
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    context = ctypes.c_void_p(lib.seccomp_init(0x7FFF0000))  # SCMP_ACT_ALLOW
    if not context:
        raise RuntimeError("seccomp_init failed")
    for name in (b"socket", b"connect", b"io_uring_setup"):
        number = lib.seccomp_syscall_resolve_name(name)
        if number < 0 or lib.seccomp_rule_add(context, 0x50000 | errno.EPERM, number, 0):
            raise RuntimeError("seccomp rule failed")
    if lib.seccomp_load(context):
        raise RuntimeError("seccomp_load failed")


def run(root):
    # R5 rebuilds PATH from sys.executable. Give it a private bin directory
    # while keeping the installed virtual environment's packages.
    venv = Path(sys.prefix)
    bin_dir = root / "bin"
    bin_dir.mkdir()
    (root / "pyvenv.cfg").write_bytes((venv / "pyvenv.cfg").read_bytes())
    (root / "lib").symlink_to(venv / "lib", target_is_directory=True)
    python = bin_dir / "python"
    python.symlink_to(sys.executable)
    for cli in ("codex", "claude", "opencode", "gemini", "ooo", "ouroboros"):
        stub = bin_dir / cli
        stub.write_text('#!/bin/sh\necho blocked >> "$(dirname "$0")/attempts"\nexit 126\n')
        stub.chmod(0o700)
    env = {
        "HOME": str(root),
        "LANG": "C.UTF-8",
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "PYTHONPATH": str(Path.cwd() / "src"),
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    restrict()
    result = subprocess.run([python, *sys.argv[1:]], env=env, check=False)
    if (bin_dir / "attempts").exists():
        raise RuntimeError("Unexpected CLI attempt")
    return result.returncode


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        sys.exit(run(Path(tmp)))
