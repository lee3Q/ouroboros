"""Run both generation and completion under the same import root for each arm."""

import asyncio
import json
import os
from pathlib import Path
import sys

src = Path.cwd()
arm = "current" if src.name == "base" else "5"
out = src.parent / ("badge-" + arm)
out.mkdir()
os.chdir(src.parent / "experiments/p2-0410")
sys.argv = ["replay", arm, str(out)]
script = src / "tests/approved_seed_f2/replay.py"
scope = {"__file__": str(script)}
exec(
    compile(script.read_text().split("async def main():")[0], str(script), "exec"),
    scope,
)
flow = scope["flow"]
assert Path(sys.modules["ouroboros"].__file__).is_relative_to(src)


async def replay():
    for name, vote, turns, active, fields in scope["cases"]:
        await scope["generate"](
            name,
            flow.goal,
            flow.ac,
            turns,
            [flow.keep] + (active or []),
            vote == "hold",
        )
        if vote == "hold":
            assert not (out / f"{name}.yaml").exists()
            continue
        path = out / name
        path.mkdir()
        seed = flow.Seed.from_dict(
            scope["yaml"].safe_load((out / f"{name}.yaml").read_text())
        )
        await flow.exercise(path, "F2", seed, fields)
        row = json.loads((path / f"{arm}-F2.json").read_text())
        assert row["file_ok"] == (arm == "5")
        assert len(row["calls"]) == 5
        for i, call in enumerate(row["calls"]):
            assert not call["history"] and not call["unmarked"]
            assert call["rules"] == (
                [flow.keep] + active if not i or arm == "5" else []
            )
        print(
            "PAIR",
            json.dumps(
                [arm, name, row["calls"][-1]["after"], row["file_ok"]], sort_keys=True
            ),
        )


asyncio.run(replay())
