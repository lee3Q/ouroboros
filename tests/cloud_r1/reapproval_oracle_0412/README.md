# Reapproval record oracle

Auto ledger and Seed persistence review. The two product revisions share a lockfile.

* Before (#5) `356915ee36742628f016fb803d0bfe1c6ef3f779`
* After (#19) `43ce67772ae02ba38528c337de44aafb3aa8f236`

## Reproduce from the harness checkout

Use an environment with Python 3.12 and the locked dependencies. The temporary
home isolates application data initialized by imports. Each failing command
returns 1 deliberately. Run the commands individually.

```sh
uv sync --frozen --python 3.12 --no-install-project
scratch=$(mktemp -d)
git archive 356915ee36742628f016fb803d0bfe1c6ef3f779 src | tar -x -C "$scratch"
export HOME="$scratch" PYTHONDONTWRITEBYTECODE=1
check=tests/cloud_r1/reapproval_oracle_0412/check.py
PYTHONPATH=src .venv/bin/python "$check" control duplicate return space separator
PYTHONPATH=src .venv/bin/python "$check" nel
PYTHONPATH="$scratch/src" .venv/bin/python "$check" --before control duplicate return space nel
PYTHONPATH=src .venv/bin/python "$check"
PYTHONPATH=src .venv/bin/python "$check" --generate
PYTHONPATH="$scratch/src" .venv/bin/python "$check" --before --generate
```

## Expected records

Each input round appends one quote even when the same answer repeats.
One event may cover two sections. For each targeted section and explicit draft
key the former current decision becomes weak and the new confirmed decision
takes the next local revision. Other slots retain their state. Each fixture
question has its own key per section. No string comparison drives transitions.
Decision order within a round is immaterial. The oracle prepares every prefix
before intake. The older schema supports ledger status and source checks and
Seed quote comparisons only. A legacy quote alone supplies no chronology.

The fixture replaces command transport with JSON stdout text. Production code
parses that text, applies requester answers, saves and reloads AutoStore JSON,
and rebuilds the ledger after every turn. An uninterrupted ledger checks resume
parity. Seed synthesis, dict reconstruction, carryover from the prior Seed,
save_seed/load_seed YAML and a second carryover use production functions.
No product doubles. This covers record resume only. No driver restart, model,
runner, or semantic interpretation of withdrawals. Blank or malformed replies,
replayed round IDs, reconstruction of mixed legacy chronology and inferred
equivalence across languages or Unicode spellings are outside these checks.

## Evidence

* A = 10 rows, B = 25 rows. A,B passes both versions. A,A becomes A and
  A,B,A becomes A,B before. Both retain every round after, with only the last
  confirmed per targeted slot. The two-section A event has one quote.
* Of 13 named traces, 6 passed before and 12 after. The separate legacy check
  passed after. Seed 412 generates 24 traces of 3–7 rounds. Before, the first
  mismatch was synthesis in 15 and YAML in 5. After, 15 passed and all 9
  traces containing U+0085 failed at YAML. The reducer enumerates subsequences
  of the first witness per stage by increasing length, renumbering rounds.
* Minimal remaining witness on both revisions is one round, one section,
  Rows?, JSON `{"answer":"a\u0085b"}`. The ledger and Seed dict retain U+0085.
  Reading the saved YAML yields `a b`. Carryover then retains both spellings.
  On #19 **both** records say confirmed for constraints.q0.requester,
  constraints, round 1, revision 1. Ordinary space and U+2028 controls pass.
  The quote corruption predates #19. The duplicate decision is visible in
  its new schema. This is a persistence finding for the Auto Seed owner.
