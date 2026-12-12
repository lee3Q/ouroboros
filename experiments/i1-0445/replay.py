import json
import os
from pathlib import Path
import subprocess as sp
import sys
import runpy

if os.getenv("I1_OFFLINE") != "1" or not __debug__:
    raise SystemExit("Use offline.py")
HERE = Path(__file__).resolve().parent
repo = Path.home() / "local"
X1 = "b3cbc9eff966c447a177306ae588dd53c17ffc23"
P2 = "2a3b26be8447b1fbfd570efe8c658cd23a82680e"
pins = dict(
    C7="22eb64db70adafd8fb21f8ccb1ae7534e035ff2e",
    C6="8b3360bc36611c79983f624131c7c8f4f97cb075",
    C5="148dbe917632421db90ae5490e7405e79a5e80f6",
    PR19="43ce67772ae02ba38528c337de44aafb3aa8f236",
)
sp.run(["git", "clone", "-q", "--shared", "--no-checkout", HERE.parents[1], repo], check=True)
os.chdir(repo)
for sha, folder in [(X1, "cloud_x1"), (P2, "p2-0410")]:
    sp.run(
        ["tar", "xf", "-"],
        input=sp.check_output(["git", "archive", sha, "experiments/" + folder]),
        check=True,
    )
x = repo / "experiments/cloud_x1"
assert (x / "fixture.json").read_bytes() == (HERE / "fixture.json").read_bytes()
assert (
    sp.check_output(["git", "rev-parse", P2 + ":experiments/p2-0410/evidence"], text=True).strip()
    == "dbb8267dd6c7f0109198e472cc77f605916a312c"
)
m = runpy.run_path(str(x / "matrix.py"))
m["PINS"].update(pins)
if "p2" in sys.argv:
    sp.run(["bash", "experiments/p2-0410/run.sh"], check=True)
    print("P2 full diff clean", flush=True)
if "x1" in sys.argv:
    for row in m["ROWS"] + ["C5"]:
        print(json.dumps(m["run"](row), sort_keys=True), flush=True)
for label in ("C7", "C6", "PR19"):
    if label in sys.argv:
        dest = repo / label
        dest.mkdir()
        sp.run(
            ["tar", "xf", "-", "-C", dest],
            input=sp.check_output(
                ["git", "archive", pins[label], "src", "tests", "pyproject.toml"]
            ),
            check=True,
        )
        sp.run(
            [sys.executable, HERE / "boundary.py", label, x / "probe.py"],
            cwd=dest,
            env=dict(os.environ, HOME=str(dest), PYTHONPATH=str(dest / "src")),
            check=True,
            timeout=150,
        )
if "extra" in sys.argv:
    # Only change the temporary X1 probe. A withheld successor is observable now.
    file = x / "probe.py"
    code = file.read_text()
    a = code.index('            assert run.result_meta.get("chained')
    b = code.index("            record =", a)
    code = (
        code[:a]
        + """            observed["enqueue"] = "chained_evaluate_job_id" in run.result_meta
            observed["order"] = "".join(calls)
            observed["completion"] = run.result_meta["completion_pass"]
            assert observed["enqueue"] == bool("repair" in observed or "clean" in observed)
            if broken:
                assert not (w / "transcript").exists() or observed["enqueue"]
                observed["file_violation"] = "transcript" in product.read_text()
                assert observed["file_violation"]
"""
        + code[b:]
    )
    # The original reviewer executes the product in place. Inspect source before
    # that call so the reviewer itself cannot create the forbidden file.
    code = code.replace(
        'elif ballot() != "BLUE":',
        'elif "transcript" in product.read_text():\n                reply = "- ballot.py saved a transcript"\n            elif ballot() != "BLUE":',
    )
    file.write_text(code)
    for row in ["C6", "C7", "C7+C5", "7+8+15+C7+C5"]:
        result = m["run"](row)
        assert result["broken"]["enqueue"] == (row == "C6")
        assert result["broken"]["completion"]["final_recheck"] == "found"
        assert result["normal"]["enqueue"]
        print(json.dumps(result, sort_keys=True), flush=True)
if "retained" in sys.argv:
    sp.run(
        ["tar", "xf", "-"], input=sp.check_output(["git", "archive", pins["C7"], "src"]), check=True
    )
    sp.run(
        [sys.executable, HERE / "retained.py", repo / "experiments/p2-0410/evidence"],
        env=dict(os.environ, PYTHONPATH=str(repo / "src")),
        check=True,
    )
if "controls" in sys.argv:
    if not (repo / "src").exists():
        sp.run(
            ["tar", "xf", "-"],
            input=sp.check_output(["git", "archive", pins["C7"], "src"]),
            check=True,
        )
    sp.run(
        [
            sys.executable,
            HERE / "controls.py",
            repo / "experiments/p2-0410/evidence/plain/19-D5.json",
        ],
        env=dict(os.environ, PYTHONPATH=str(repo / "src")),
        check=True,
    )
