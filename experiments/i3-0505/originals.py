import os
from pathlib import Path
import runpy
import subprocess
import sys

t = Path.cwd()
py = sys.executable
os.defpath = os.environ["PATH"]  # keep traps even in P1's minimal child environment
sys.argv = [str(t / "conformance/p1/probe.py"), str(t)]
runpy.run_path(sys.argv[0], run_name="__main__")
subprocess.run(
    ["bash", "tests/approved_seed_f2/replay.sh"],
    cwd=t / "base",
    env=dict(os.environ, PYTHONPATH=str(t / "base/src")),
    check=True,
)
