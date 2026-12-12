# Auto answer authority after Seed restore

**Hold policy changes.** Across 24 independent cases, 4 put the probe in a
constraint or criterion, 7 show a Current requester decision and 13 do neither.
No routed non-answer, auto refinement or deadline fill became Current or a hard
condition. Two schema-only combinations bind despite an inferred status.

## One-minute check

From the repository root with Python 3.12 and uv, install dependencies once.
Run the remaining commands in Bash. Only the install needs package access.

```bash
uv sync --frozen --group dev --no-install-project --python 3.12
suite=tests/assumption_authority_a1
offline() {
  env -i PATH=/usr/bin:/bin PYTHONPATH="${source_tree:-src}:." PYTHONDONTWRITEBYTECODE=1 \
    .venv/bin/python "$suite/offline.py" "$@"
}
offline "$suite" -v
offline "$suite" tests/unit/auto/test_{seed_yaml_roundtrip,provenance_gate,sourced_worker_scope,ledger_seed,requester_answers_verbatim}.py tests/unit/orchestrator/test_auto_reapproval.py
```

The two runs give 24 and 105 passes respectively, with the former included in
the latter. The isolated launcher skips project conftests and plugin discovery,
uses a temporary HOME and CLI stubs, and rejects Python process launches, DNS
and external sockets. Local asyncio socket pairs work. Each run reported an
empty blocked-attempt list. This is a Python guard, not OS-wide confinement.

Compare the same fixtures with the earlier source tree, then inject a known
bad projection into a disposable copy of the test. The negative control should
fail only the refined case at the sourced criterion assertion. The explicit
reply still passes. The injection simulates a defect in restored data.

```bash
scratch=$(mktemp -d)
git archive 43ce67772ae02ba38528c337de44aafb3aa8f236 src | tar -x -C "$scratch"
source_tree="$scratch/src" offline "$suite"
sed '/^    scope = seed.sourced_scope$/a\
    if role == "guess":\
        scope = scope.model_copy(update={"acceptance_criteria": (A,)})\
        seed = seed.model_copy(update={"sourced_scope": scope})' \
  "$suite/test_authority.py" > "$scratch/test_negative.py"
offline "$scratch/test_negative.py" -k 'refined or explicit' --tb=short
```

Both 43ce67772ae02ba38528c337de44aafb3aa8f236 and its descendant
7eb77449fbd5d7c75fd4198a517349d6fd8275fb pass all 24 unchanged cases.
The latter adds YAML escaping. The experiment changes no production code.

## Oracle and observations

The fixture uses the same sentence, `Display 37 rows`, across sources.
Expected destinations and revision labels are literal test inputs. No answer
text classifier, simulated worker choice or inferred intention determines a pass.

| Input | Cases | Result for the probe |
| --- | ---: | --- |
| Explicit reply, correction and reapproval, confirmation then timeout, confirmation then timeout and reconfirmation, empty then confirmed | 5 | Current for the last actual reply. A timeout alone leaves the question open alongside the prior confirmation |
| Empty, timeout, invalid output, untouched template | 4 | Open question. No drafted answer reaches the worker |
| Refiner alone | 1 | Labelled assumption in the system prompt, absent from the task criteria and completion prompts |
| Confirmed preference in criterion or constraint | 2 | Binding in the named section |
| Defaulted preference, inferred inference, deadline fill, confirmed assumption, default non-goal, default convention, conservative default | 7 | Record only |
| Inferred preference with derived user_confirmed or explicit model_inferred origin | 2 | Binding criterion in both cases |
| Saved requester decisions, confirmed / inferred / reconfirmed | 3 | Current / Unresolved / History plus Current |

In `auto/ledger.py`, the documented `LedgerEntry.binds_seed` rule uses
evidence-backed content and a resolved status other than DEFAULTED. INFERRED
is resolved. Decision provenance separately records origin. A plain
`user_preference` with INFERRED and explicit `model_inferred` therefore
reaches the task and review criteria even though its audit count is model-derived.
The same inferred status on a requester quote with user provenance produces
Unresolved under `core/seed_contract_prompt.py`. The latter explicitly gives
no approval. No built-in Auto writer setting the mixed state was identified.

Conversely, unstamped DEFAULTED convention and non-goal probes each raise
`user_confirmed` from one (the goal) to two without adding a binding condition.
Counts alone cannot establish approval. Changing which axis wins for imported
mixed records needs a policy decision. The separate reviewed-manifest path at
716b5ae98823cc3782669090c0b5e478b547af88 rejects pending decisions. Auto has
no equivalent pending-approval event. A missed reply does not revoke an answer.
The earlier handoff test at 1c9d00c182afb32296d079a61933f43341a336cf starts
with a constructed Seed and checks similar wording across roles.

## Boundaries

Ten cases start with a fixed AutoAnswer and exercise real settle, requester
routing and apply. Only refiner output and requester transport are scripted.
Deadline fill uses real auto_fill_remaining with a fixed proposal. Remaining
inputs are ledger or decision snapshots, including a synthetic inferred status
on a saved requester entry. Each case starts fresh. The snapshots do not
establish a live transition into a pending state.

AutoStore saves and reloads the ledger. Deterministic synthesis and
AutoPipeline._record_generated_seed build the sourced scope. save_seed and
load_seed round-trip YAML. RUN resume is checked first through the file loader
and then through the stored artifact, with full Seed equality. The checks use
SeedContract, runner system/task prompts and completion review, play plan,
recheck and fix builders. No interview backend, model-generated Seed, worker
execution, browser or grading result is required or measured by the 24 cases.
