"""Run each immutable combination in a fresh process and a private clone."""

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BASE = "0a73acfb96435c7736d51ccd1001787252fc242d"
PINS = {
    "5": "356915ee36742628f016fb803d0bfe1c6ef3f779",
    "7": "1fdb58cefe6c08662be3133f2c0f60551fba2c63",
    "8": "0ffbdafcb6aafc7c2b911d107dedb67ff7eccd6d",
    "15": "e444180d54696d5fde4217ebdac906d50a21e52d",
    "13": "dc549d047477f801cdbf359dc88118159beb2342",
    "14": "9ec305f666fe55d77c2c3064a0bbfa04c6a285fe",
    "C4": "68532156e266737181a03db82983a8441f301273",
}
ROWS = [
    "base",
    "5",
    "7",
    "8",
    "15",
    "7+8",
    "5+15",
    "13",
    "14",
    "C4",
    "13+14",
    "13+C4",
    "5+13",
    "5+7+8+15+13+14+C4",
]


def run(row):
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        repo = root / "repo"
        subprocess.run(["git", "clone", "-q", "--shared", "--no-checkout", ROOT, repo], check=True)

        def git(*args):
            return subprocess.check_output(
                [
                    "git",
                    "-C",
                    repo,
                    "-c",
                    "user.name=X1",
                    "-c",
                    "user.email=x1@example.invalid",
                    *args,
                ],
                text=True,
            ).strip()

        head = BASE
        for key in [] if row == "base" else row.split("+"):
            pin = PINS[key]
            tree = git("merge-tree", "--write-tree", head, pin)
            head = git("commit-tree", tree, "-p", head, "-p", pin, "-m", "local X1")
        git("checkout", "-q", "--detach", head)
        env = dict(
            HOME=tmp,
            PATH=os.environ["PATH"],
            PYTHONPATH=str(repo / "src"),
            PYTHONDONTWRITEBYTECODE="1",
            NO_COLOR="1",
        )
        if row == ROWS[-1]:
            t = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pytest",
                    "-q",
                    "tests/unit/mcp/tools/test_run_evaluate_chaining.py::test_chained_evaluation_sees_rechecked_product_in_execution_worktree",
                ],
                cwd=repo,
                env=env,
                capture_output=True,
                text=True,
                timeout=120,
            )
            if t.returncode or "1 passed" not in t.stdout:
                raise RuntimeError(t.stdout[-1000:] + t.stderr[-800:])
        proc = subprocess.run(
            [sys.executable, HERE / "probe.py"],
            cwd=repo,
            env=env,
            text=True,
            capture_output=True,
            timeout=150,
        )
        if proc.returncode:
            raise RuntimeError(proc.stdout[-600:] + proc.stderr[-1800:])
        data = json.loads(
            next(line[3:] for line in proc.stdout.splitlines() if line.startswith("X1="))
        )
        return dict(
            pr15_test=row == ROWS[-1], row=row, tree=git("rev-parse", "HEAD^{tree}"), **data
        )


if __name__ == "__main__":
    failed = False
    for name in sys.argv[1:] or ROWS:
        assert name in ROWS
        result = run(name)
        print(json.dumps(result, sort_keys=True), flush=True)
        failed |= bool(result["failures"])
    sys.exit(int(failed))
