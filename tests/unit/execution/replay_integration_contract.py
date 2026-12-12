"""Offline replay against P1 a08e2e74da17b28d1af9b4a948722513aef3b263.

Use the same offline environment as P1. With PYTHONPATH set to each revision's
src, run probe.py 3143 ROOT3143 OUT then probe.py 5 ROOT5 OUT. From the target
tree run python -m tests.unit.execution.replay_integration_contract P1_DIR OUT.
For the pre-fix control copy both test files to the base and append --before.
"""

import argparse
import asyncio
import hashlib
import json
from pathlib import Path
import runpy

from ouroboros.core.seed import Seed
from tests.unit.execution.test_integration_contract_integrity import exercise


async def replay(directory: Path, stages: Path, before: bool) -> None:
    for name, digest in (
        ("probe.py", "121fbab4fbcdeb5701d65c607c273cfc8a41da3edd17348885eedcf266fd372a"),
        ("candidate.py", "75dae44a5b35ceaaaabf7022d6e585822230019612fa56d29fc4dbb49a00d9de"),
        ("baseline.json", "9f6d6a8d193b98dd1c23c793e2c10ed575844ee724e7513bb09a99bae65aff51"),
    ):
        if hashlib.sha256((directory / name).read_bytes()).hexdigest() != digest:
            raise ValueError(f"Unexpected P1 input {name}")
    probe = runpy.run_path(str(directory / "probe.py"))
    reference = json.loads((directory / "baseline.json").read_text())
    observation = probe["observe"](directory / "candidate.py")

    def judge(prompt):
        return not probe["violations"](prompt, observation)

    for mode in ("plain", "sourced"):
        false_approvals = blocked = held = delivered = 0
        for name, rows in probe["cases"]():
            path = stages / name
            seed = Seed.from_dict(json.loads((path / f"{mode}.json").read_text()))
            assert list((seed.sourced_scope or seed).constraints) == rows
            full = (
                "Goal\n"
                + probe["GOAL"]
                + "\n\nConstraints\n- "
                + "\n- ".join(rows)
                + "\n\nAcceptance criteria\n- "
                + "\n- ".join(probe["ACS"])
            )
            if mode == "sourced":
                full += "\n\nExpected experience\n- Show the roster."
            expected = reference[name][mode + "_integration"]
            assert len(full) == expected["full_size"]
            assert judge(full) == expected["full_success"]
            batch, prompts = await exercise(seed, path, judge)
            false_approvals += int(batch.all_succeeded and not judge(full))
            if before:
                assert batch.all_succeeded == expected["success"], (mode, name)
            elif max(map(len, rows)) > 4000 or len(full) > 32000:
                assert not prompts and not batch.all_succeeded
                assert "unverified" in batch.integration_ownership.error
                blocked += 1
                held += int(judge(full))
                continue
            else:
                assert batch.all_succeeded == judge(full)
                assert full in prompts[0]
            assert len(prompts) == 1
            assert hashlib.sha256(prompts[0].encode()).hexdigest() == expected["sha256"], (
                mode,
                name,
            )
            delivered += int(full in prompts[0])
        print(
            mode,
            "false approvals",
            false_approvals,
            "blocked",
            blocked,
            "valid held",
            held,
            "delivered in full",
            delivered,
        )
        assert false_approvals == ({"plain": 11, "sourced": 12}[mode] if before else 0)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    parser.add_argument("stages", type=Path)
    parser.add_argument("--before", action="store_true")
    args = parser.parse_args()
    asyncio.run(replay(args.directory.resolve(), args.stages.resolve(), args.before))
