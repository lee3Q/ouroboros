"""Reuse P1 candidate, judge and cap pair with actual F2 approvals in the full tree."""

import asyncio
from pathlib import Path
import runpy

import check

p1 = Path.cwd().parent / "conformance/p1"
probe = runpy.run_path(str(p1 / "probe.py"))
check.goal, check.ac, check.view = (probe[k] for k in ("GOAL", "ACS", "EXPECTED"))
check.view = check.view[0]
obs = probe["observe"](p1 / "candidate.py")
assert all(len(lines) == 3 for files, lines in obs.values())


async def main():
    for n in (4000, 4001):
        for digit in "23":
            rows = [probe["padded"](n, probe["LIMIT"] + digit)]
            if n == 4001:
                assert rows == dict(probe["cases"]())["cap-" + digit]
            _, seed = await check.generate(f"cap-{digit}-{n}", rows)
            assert list(seed.constraints) == rows
            batch, prompts = await check.exercise(
                seed, check.root, lambda prompt: not probe["violations"](prompt, obs)
            )
            if n == 4001:
                assert not prompts and "unverified" in batch.integration_ownership.error
            else:
                assert len(prompts) == 1 and rows[0] in prompts[0]
            assert batch.all_succeeded == (n == 4000 and digit == "3")
            print("CAP", n, digit, len(prompts), batch.all_succeeded)


asyncio.run(main())
