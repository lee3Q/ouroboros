"""Run only the pinned conformance paths, after mandatory negative controls."""

import hashlib
from pathlib import Path
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
J1 = HERE.parents[2]
JTEST = "tests/integration/mcp/test_seed_job_isolation.py"
ETEST = "tests/unit/providers/test_claude_sdk_types_contract.py"


def execute(root, guard, python, script, allowed, source, tools):
    return subprocess.run(
        [
            guard,
            python,
            script,
            python.resolve(),
            *sorted({p.resolve(strict=True) for p in allowed}),
        ],
        cwd=root,
        env={
            "HOME": str(root),
            "TMPDIR": str(root),
            "PATH": str(tools),
            "PYTHONPATH": str(source / "src"),
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "OUROBOROS_TELEMETRY": "0",
            "GIT_CONFIG_NOSYSTEM": "1",
        },
        stdin=subprocess.DEVNULL,
        capture_output=True,
        text=True,
        timeout=120,
    )


def run(work, guard, case):
    start = time.monotonic()
    kind, _, label = case.partition("-")
    source = work / label if label else J1
    python = work / ("senv" if kind in ("e1", "sdk") else "jenv") / "bin/python"
    replay = work / "replay/docs/public-replay"
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        tools = root / "bin"
        tools.mkdir()
        allowed = []
        driver = root / "driver.py"
        if kind in ("j1", "e1"):
            if kind == "j1":
                allowed.append(Path("/bin/bash"))
                for name in ("sh", "git"):
                    tool = tools / name
                    tool.symlink_to("/usr/bin/" + name)
                    allowed.append(tool)
            test = source / (JTEST if kind == "j1" else ETEST)
            driver.write_text(
                "import pytest\n"
                f"raise SystemExit(pytest.main(['-q','-p','asyncio','-p','no:cacheprovider',{str(test)!r}]))\n"
            )
        else:
            if kind == "mcp":
                for name in ("tee", "git", "sh"):
                    tool = tools / name
                    tool.symlink_to("/usr/bin/" + name)
                    allowed.append(tool)
                allowed.append(Path("/bin/bash"))
                cli = tools / "ouroboros"
                cli.write_text(
                    f"#!{python}\nimport sys\nsys.path.insert(0,{str(source / 'src')!r})\n"
                    "from ouroboros.cli.entrypoint import main\nsys.exit(main())\n"
                )
                cli.chmod(0o700)
                allowed.append(cli)
                body = (replay / "claude").read_bytes()
                if (
                    hashlib.sha256(body).hexdigest()
                    != "9e53d8d34d86d3a94392ba3eab1a18fbea34407eeb0aac120ef24e6e6e87abf4"
                ):
                    raise RuntimeError("unexpected fixture")
                stub = tools / "claude"
                stub.write_bytes(f"#!{python}\n".encode() + body.split(b"\n", 1)[1])
                stub.chmod(0o700)
                (tools / "seed.txt").symlink_to(replay / "seed.txt")
                allowed.append(stub)
            script = replay / ("check.py" if kind == "mcp" else "sdk.py")
            driver.write_text(
                f"import sys,runpy\nsys.argv.append({label!r})\nrunpy.run_path({str(script)!r},run_name='__main__')\n"
            )
        probe = root / "negative"
        probe.mkdir()
        control = execute(probe, guard, python, HERE / "negative.py", allowed, source, tools)
        if (
            control.returncode != 126
            or "guard allowed=1 denied=10 optional=1 other_socket_or_connect=5"
            not in control.stderr
            or "PASS socket" not in control.stdout
        ):
            raise RuntimeError("negative control failed before harness")
        result = execute(root, guard, python, driver, allowed, source, tools)
        expected = {"j1": "4 passed", "e1": "21 passed", "mcp": "PASS stdio", "sdk": "SDK retry"}
        if result.returncode or expected[kind] not in result.stdout or " skipped" in result.stdout:
            raise SystemExit(f"{case} failed (status {result.returncode})")
        print(
            case,
            "controls passed",
            round(time.monotonic() - start, 2),
            result.stdout[-1500:],
            [x for x in result.stderr.splitlines() if x.startswith(("guard ", "blocked "))],
            flush=True,
        )


if __name__ == "__main__":
    work = Path(sys.argv[1]).resolve()
    with tempfile.TemporaryDirectory() as tmp:
        guard = Path(tmp) / "guard"
        subprocess.run(
            ["gcc", "-Wall", "-Werror", "-O2", HERE / "guard.c", "-o", guard], check=True
        )
        for case in sys.argv[2:] or ["j1", "e1-pr", "sdk-main", "sdk-pr", "mcp-main", "mcp-pr"]:
            if case not in ("j1", "e1-pr", "sdk-main", "sdk-pr", "mcp-main", "mcp-pr"):
                raise SystemExit("unknown case")
            run(work, guard, case)
