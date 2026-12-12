"""Offline Linux probe for two installed Ouroboros profiles and a mixed control."""

import argparse
import json
from pathlib import Path
import subprocess
import tempfile

# Loaded before the console script or SDK imports. Keep the login shell inert.
GUARD = """
import socket, sys
def guard(event, args):
    if event == "subprocess.Popen" and args[0] == "/bin/false":
        return
    if event in {"subprocess.Popen", "os.system", "os.exec", "os.posix_spawn",
                 "socket.connect", "socket.getaddrinfo", "socket.sendto"} or (
        event == "socket.__new__" and args[1] in (socket.AF_INET, socket.AF_INET6)
    ):
        expected = (
            (event == "socket.getaddrinfo" and args[:2] == ("pypi.org", 443))
            or (event == "subprocess.Popen" and args[0] == "ps")
        )
        print("blocked probe" if expected else "DENIED", event, file=sys.stderr)
        raise PermissionError(event)
sys.addaudithook(guard)
print("guard active", file=sys.stderr)
"""

REQUEST = (
    json.dumps(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2026-07-28",
                "capabilities": {},
                "clientInfo": {"name": "profile-check", "version": "1"},
            },
        }
    )
    + "\n"
)


def run(venv, *args, bare=False, source=None):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        (home / "sitecustomize.py").write_text(GUARD)
        if not bare:
            for name in ("claude", "codex", "opencode"):
                stub = home / name
                stub.write_text("#!/bin/sh\necho DENIED >&2\nexit 97\n")
                stub.chmod(0o700)
        result = subprocess.run(
            [venv / "bin" / args[0], *args[1:]],
            cwd=home,
            text=True,
            input=REQUEST,
            capture_output=True,
            timeout=60,
            env={
                "HOME": tmp,
                "PATH": tmp,
                "SHELL": "/bin/false",
                "PYTHONPATH": tmp if source is None else f"{tmp}:{source}/src",
                "OUROBOROS_TELEMETRY": "0",
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        )
        assert "guard active" in result.stderr and "DENIED" not in result.stderr, result
        return result


def probe(venv, profile, source=None):
    cli = ("ouroboros", "mcp", "serve")
    help_result = run(venv, "ooo", "interview", "--help", source=source)
    assert help_result.returncode == 0 and "interview" in help_result.stdout, help_result
    if profile == "server":
        default = run(venv, *cli, bare=True, source=source)
        assert default.returncode == 1 and "--runtime" in default.stderr, default
        fallback = run(venv, *cli, source=source)
        assert fallback.returncode == 0 and "claude-cli" in fallback.stderr, fallback
        assert json.loads(fallback.stdout)["result"]["serverInfo"], fallback
        print("default rejected without executables, initialized with CLI stub on PATH")
    result = run(venv, *cli, "--runtime", "claude-cli", source=source)
    if profile == "server":
        assert result.returncode == 0, result
        reply = json.loads(result.stdout)
        assert reply["id"] == 1 and reply["result"]["serverInfo"], reply
        print(profile, "initialize", reply["result"]["protocolVersion"])
    else:
        reason = {
            "sdk": "MCP SDK v2 server API unavailable",
            "mixed": "Unsupported package profiles",
        }[profile]
        assert result.returncode == 1 and reason in result.stderr and not result.stdout, result
        print(profile, "rejected before initialize", reason)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("venv", type=Path)
    parser.add_argument("profile", choices=["server", "sdk", "mixed"])
    parser.add_argument("--e1", type=Path, help="detached E1 checkout")
    parser.add_argument("--retry", type=Path, help="R8 sdk.py fixture")
    args = parser.parse_args()
    if not __debug__:
        parser.error("assertions must be enabled")
    venv = args.venv.resolve()
    source = args.e1.resolve() if args.e1 else None
    probe(venv, args.profile, source)
    if args.profile == "server":
        return
    if args.retry:
        retry = run(
            venv, "python", str(args.retry.resolve()), "pr" if source else "main", source=source
        )
        assert retry.returncode == 0, retry
        print(retry.stdout.strip())
    if source:
        contract = source / "tests/unit/providers/test_claude_sdk_types_contract.py"
        tests = run(
            venv,
            "python",
            "-m",
            "pytest",
            "-q",
            "-c",
            "/dev/null",
            "--asyncio-mode=auto",
            "--noconftest",
            "-p",
            "no:cacheprovider",
            str(contract),
            source=source,
        )
        assert tests.returncode == 0 and "21 passed" in tests.stdout, tests
        print(tests.stdout.strip())


if __name__ == "__main__":
    main()
