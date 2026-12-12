# Restart integrity probe

Run from the repository root on Linux with Git and uv. Baseline is
`88b334fc8c1e5346e89c01685e735c246d3845a1`.

```sh
uv sync --frozen --group dev
probe=tests/resume_integrity_0505/probe.py
.venv/bin/python "$probe"
.venv/bin/python "$probe" --kill-writer
.venv/bin/python "$probe" --check-progress
```

The first two commands after setup characterize the baseline and pass **including
the two known anomalies**. The last is a diagnostic assertion and exits 1 on
this revision. It flags dispatch of AC 0 after durable completion in the two
edge cases below. It is intentionally outside pytest discovery.

## Two separate entry points

* CLI `run workflow --orchestrator --resume <session_id> <seed.yaml>` passes
  a caller-supplied Seed to `OrchestratorRunner.resume_session` in
  `src/ouroboros/cli/commands/run.py`. The probe calls that runner API directly.
  A synthetic runtime produces a usage-limit pause. The creating runner can
  resume to COMPLETED. A new Python interpreter recovers the original session,
  execution and Seed IDs from SQLite through SessionRepository. Lost local
  authority yields `process_local_resume_unavailable` and FAILED with zero
  runtime calls, even with the other session's Seed. That rejection precedes
  Seed validation. A legacy RUNNING record without a contract also fails closed.
  COMPLETED and CANCELLED stay terminal.
* Independently, `ParallelACExecutor.execute_parallel` receives a deterministic
  Seed and dependency plan. Only the single-AC worker is synthetic. The real
  executor emits events and writes CheckpointStore files. The barrier cancels
  after a successful save. With `--kill-writer` the last save instead signals
  the parent to kill and reap its own waiting child before database cleanup.
  The reader checks SQLite level completion events and checkpoint statuses
  before running in a different directory with the same basename. The task
  directory stays pinned except for the workspace control.

| Case | A dispatch | B dispatch | B result |
| --- | --- | --- | --- |
| Same plan, after level one | 0 | 1 | both successful |
| After last level, before return | 0, 1 | none | both successful |
| Omit optional ac_outcomes | 0 | 1 | both successful |
| New workspace, Seed, goal under same Seed ID, execution or session (separate controls) | 0 | 0, 1 | new work, both successful |
| Remove completed_levels and recompute hash | 0 | 0, 1 | repeated 0, both successful |
| Reverse dependency order with unchanged checkpoint | 0 | 0 | repeated 0, unexecuted 1 reported failed |

In `orchestrator/parallel_executor.py`, matching uses workspace, session,
execution and a fingerprint of Seed and executor policy. Recovery defaults a
missing level count to zero and applies the saved count to the **incoming**
stage order. The incomplete record is a synthetic, internally inconsistent
payload. No torn write was observed. Replanning changes the input dependency
graph from 0 → 1 to 1 → 0. The probe does not demonstrate the CLI producing
that change or bypassing its authority check. Neither case measures effects
before commit, provider retries, or a general exactly-once guarantee.

The child environment contains only local Git and denying provider stubs on
PATH. An audit hook blocks Python socket connects, DNS and unapproved process
launches. A fixed Bash availability check and Git inspection are allowed.
Two existing TestForkFromHostSession methods exercise worker handle routing
with fake transport. No provider conversation is restored. First-load
"Checkpoint not found" warnings are expected on fresh keys.
