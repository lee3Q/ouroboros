"""Linux-only offline runner for synthetic interview usage tests."""

import ctypes
import errno
import os
from pathlib import Path
import sys
import tempfile


def restrict_process() -> None:
    """Fail closed before importing any test or product modules."""
    lib = ctypes.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype = ctypes.c_void_p
    allow = 0x7FFF0000
    deny = 0x00050000 | errno.EPERM
    ctx = ctypes.c_void_p(lib.seccomp_init(allow))
    if not ctx.value:
        raise RuntimeError("Cannot initialize seccomp")
    # asyncio uses socketpair for local wakeups.
    for name in (b"execve", b"execveat", b"connect", b"socket"):
        number = lib.seccomp_syscall_resolve_name(name)
        if number < 0 or lib.seccomp_rule_add(ctx, deny, number, 0):
            raise RuntimeError(f"Cannot block {name!r}")
    if lib.seccomp_load(ctx):
        raise RuntimeError("Cannot load seccomp filter")
    lib.seccomp_release(ctx)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        os.environ.clear()
        os.environ.update(HOME=home, PATH=home, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
        for name in ("claude", "codex", "gemini", "ooo", "ouroboros"):
            stub = Path(home, name)
            stub.write_text("#!/bin/sh\nexit 126\n")
            stub.chmod(0o700)
        restrict_process()
        import pytest

        raise SystemExit(
            pytest.main(
                [
                    "-p",
                    "pytest_asyncio.plugin",
                    "-q",
                    "--tb=short",
                    "tests/unit/bigbang/test_interview_usage_ledger.py",
                    *sys.argv[1:],
                ]
            )
        )
