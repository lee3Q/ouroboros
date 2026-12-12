"""Linux offline checks. Run with a profile's Python from the checkout."""

from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
BIN = Path(sys.executable).parent
GUARD = """
import os, socket, sys
def audit(event, args):
    if event == "subprocess.Popen" and args[0] in (
        "/bin/false", os.environ["HOME"]+"/peer", os.environ["PROBE_SERVER"]
    ):
        return
    if event in ("subprocess.Popen","os.system","os.exec","os.posix_spawn",
                 "socket.connect","socket.getaddrinfo","socket.sendto") or (
        event == "socket.__new__" and args[1] in (socket.AF_INET,socket.AF_INET6)
    ):
        with open(os.environ["HOME"]+"/blocked","a") as log:
            print(event, str(args[0]) if event in ("subprocess.Popen","socket.getaddrinfo") else "",file=log)
        raise PermissionError(event)
sys.addaudithook(audit)
def observe(frame, event, arg):
    if event == "return" and frame.f_code.co_name == "create_ouroboros_server":
        print("composed", frame.f_locals["resolved_runtime_backend"],
              frame.f_locals["execute_runtime_backend"], file=sys.stderr)
        sys.setprofile(None)
if sys.argv[0] == os.environ["PROBE_SERVER"] and os.environ.get("TRACE_COMPOSITION"):
    sys.setprofile(observe)
print("guard active", file=sys.stderr)
"""


def run(*args, bare=False, code=0, override=None):
    with tempfile.TemporaryDirectory() as tmp:
        home = Path(tmp)
        (home / "sitecustomize.py").write_text(GUARD)
        if override in ("stages", "config"):
            (home / ".ouroboros").mkdir()
            (home / ".ouroboros/config.yaml").write_text(
                "llm:\n  backend: codex\n"
                if override == "config"
                else "orchestrator:\n  runtime_profile:\n    default: claude_mcp\n"
            )
        peer = home / "peer"
        peer.write_text("#!" + sys.executable + "\n" + (HERE / "peer.py").read_text())
        peer.chmod(0o700)
        if not bare:
            for name in ("claude", "codex", "opencode"):
                stub = home / name
                stub.write_text("#!/bin/sh\nexit 97\n")
                stub.chmod(0o700)
        result = subprocess.run(
            [BIN / args[0], *args[1:]],
            cwd=HERE.parents[1] if "-m" in args else home,
            text=True,
            input="",
            capture_output=True,
            timeout=50,
            env={
                **(
                    {override: "codex"}
                    if override in ("OUROBOROS_LLM_BACKEND", "OUROBOROS_RUNTIME")
                    else {}
                ),
                "HOME": tmp,
                "PATH": tmp,
                "SHELL": "/bin/false",
                "PYTHONPATH": tmp,
                "PROBE_SERVER": str(BIN / "ouroboros"),
                "TRACE_COMPOSITION": "1" if HERE / "server.py" in args else "",
                "OUROBOROS_TELEMETRY": "0",
                "PYTHONDONTWRITEBYTECODE": "1",
            },
        )
        blocked = (home / "blocked").read_text().splitlines() if (home / "blocked").exists() else []
        assert "guard active" in result.stderr and result.returncode == code, (
            result.stdout[-1500:],
            result.stderr[-1800:],
            blocked,
        )
        assert set(blocked) <= {"subprocess.Popen ps", "socket.getaddrinfo pypi.org"}, blocked
        return result


FLAG = "--experimental-sdk-mcp2"
SDK = ("--runtime", "claude-sdk")
CLI = ("--runtime", "claude-cli")


def reject(reason, *args, bare=False, override=None):
    p = run("ouroboros", "mcp", "serve", *args, code=1, bare=bare, override=override)
    assert reason in " ".join(p.stderr.split()) and not p.stdout, p
    print("rejected", args, reason, flush=True)


def stdio(*args):
    p = run("python", HERE / "server.py", *args)
    assert "found 0 events" in p.stdout and "disconnected" in p.stdout, p
    assert "mcp.server.shutdown" in p.stderr and p.stderr.count("guard active") >= 2, p
    runtime = "claude" if FLAG in args else "claude_mcp"
    assert f"composed {runtime} {runtime}" in p.stderr, p.stderr[-1000:]
    print("stdio events, shutdown", args, flush=True)


def check(profile):
    if profile in ("units", "contracts"):
        paths = (
            [
                "test_package_profiles.py",
                "test_dependencies_configured.py",
                "cli/test_mcp_nested_guard.py",
            ]
            if profile == "units"
            else ["providers/test_claude_sdk_types_contract.py", "cli/test_init_runtime.py"]
        )
        print(
            run(
                "python",
                "-m",
                "pytest",
                "-q",
                "-p",
                "no:cacheprovider",
                *(HERE.parent / "unit" / path for path in paths),
                bare=True,
            ).stdout
        )
        return
    if profile == "wrong":
        reject("claude-agent-sdk==0.2.176", FLAG, *SDK)
        return
    if profile == "before":
        for selection in ((), SDK, CLI):
            reject("Unsupported package profiles", *selection)
        return
    assert "interview" in run("ooo", "interview", "--help").stdout.lower()
    if profile in ("sdk", "mcp1"):
        assert "No interviews found" in run("ooo", "init", "list").stdout
    if profile in ("sdk", "joint"):
        bridge = run("python", HERE / "bridge.py")
        expected = "-32800" if profile == "joint" else "0"
        assert f"cancel {expected} EOF" in bridge.stdout, bridge
        print(bridge.stdout, flush=True)
    if profile in ("base", "sdk", "mcp1"):
        reject("MCP SDK v2 server API unavailable", *CLI)
        reject("mcp==2.3.0", FLAG, *SDK)
        return
    if profile == "server":
        reject("--runtime", bare=True)
        reject("--runtime", *SDK)
        reject("claude-agent-sdk==0.2.176", FLAG, *SDK)
        stdio(*CLI)
        stdio()
        return
    assert profile == "joint"
    for selection in ((), SDK, CLI):
        reject("Unsupported package profiles", *selection)
    for selection in ((), CLI, ("--runtime", "claude"), (*SDK, "--transport", "sse")):
        reject("requires stdio and --runtime claude-sdk", FLAG, *selection)
    reject("excludes LLM", FLAG, *SDK, "--llm-backend", "codex")
    for override in ("stages", "config", "OUROBOROS_LLM_BACKEND", "OUROBOROS_RUNTIME"):
        reject("excludes LLM", FLAG, *SDK, override=override)
    stdio(FLAG, *SDK)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Enable assertions")
    check(sys.argv[1])
