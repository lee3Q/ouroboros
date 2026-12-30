# Bivia advisory example

This offline-first example asks Bivia whether public evidence is consistent with
one acceptance criterion. The included Seed and evidence are synthetic public
examples, not real task transcripts. It uses Ouroboros's `Seed.model_validate`
and `SeedContract.from_seed` to select the effective contract criterion. The
result is advisory only: it does not approve work, evaluate a Seed, route a
model, or change any configuration. Abstention, missing evidence, and invalid
responses are never approvals.

From the repository root, with the existing development environment installed:

```sh
.venv/bin/python -m examples.bivia --criterion 1
```

The command makes no request. It prints the exact canonical UTF-8 JSON and its
SHA-256 digest. Criteria are numbered from 1. `--seed` and `--evidence` accept
the supplied JSON formats. A Seed may also use YAML (`.yaml` or `.yml`).
Each selected criterion must occur once in the contract and have exactly
one nonempty evidence entry in the evidence file.
Only its criterion text and evidence text are sent in the state; other criteria,
seed metadata, and evidence metadata are excluded. Before sending, review the
entire preview and ensure both strings are public and suitable for disclosure.

To explicitly send the exact reviewed request, set `A8_API_KEY` in the
process environment and run:

```sh
.venv/bin/python -m examples.bivia --criterion 1 --send --sha256 REVIEWED_SHA256
```

Replace `REVIEWED_SHA256` with the digest from the preview. The command rebuilds
and checks the digest before reading the key or sending. It posts once over HTTPS
to `https://api.articul8.ai/bivia/decide` with a bearer token, with no redirects
or retries, a ten-second socket timeout and a 64 KiB response limit. It never
prints the key or server error bodies. It validates the decision envelope and
prints `consistent`, `conflicting`, or `abstained` as an advisory outcome;
errors exit nonzero. No live call is needed for the offline tests:

```sh
.venv/bin/python -m unittest tests.unit.examples.test_bivia
```

## Review one citation from a completed evaluation

Use this when the checklist cites something surprising, for example when
a criterion passed but a transcript suggests the opposite. The reviewer
selects a single citation. Nothing runs automatically.

From the development checkout, point the example at your local SQLite event
store and the **evaluate job ID** returned by `ouroboros_start_evaluate`.
Use the Seed evaluated in that run. For the configured local database,
`.venv/bin/ooo job result job_EXAMPLE` shows the numbered checklist. Count
the bullets under **Evidence** for the criterion you want. Both indices
start at 1. Replace the example paths and job ID below.

```sh
.venv/bin/python -m examples.bivia --seed ./seed.yaml \
  --db-path /path/to/ouroboros.db --job-id job_EXAMPLE \
  --criterion 2 --evidence-index 1
```

### Starting with an Auto run

Auto can finish its handoff while the execution and evaluation are still
running. Take the **Job ID under Execution** from the Auto result (the
`execute_seed` job), or the `job_id` under **Execution started** in the MCP
result. The initial Auto job ID, the `auto_...` session ID and the execution
ID refer to different records.

1. Use `.venv/bin/ooo job result job_RUN` to find **Chained Evaluation Job ID**.
2. Once evaluation completes, use `.venv/bin/ooo job result job_EVALUATION`
   to pick a criterion and a citation. Use the Seed written by this Auto run.
3. Preview the citation using the original run ID.

```sh
.venv/bin/python -m examples.bivia --seed ./seed.yaml \
  --db-path /path/to/ouroboros.db --run-job-id job_RUN \
  --criterion 2 --evidence-index 1
```

The run must have a completed job record with an enqueued evaluation.
The example follows only its recorded `chained_evaluate_job_id` and checks
that both jobs belong to the same session. It never picks the newest
evaluation or follows a Ralph retry. If automatic evaluation was off, use
`--job-id` with an explicitly selected, completed evaluation instead.

### Preview and optional disclosure

The command opens the database read-only, replays the selected jobs and closes the
store before previewing the request. It never resumes a job. The preview
prints the selected text to your terminal, so use a private terminal. Check
the run and revision yourself. A matching list of criteria cannot establish
that the working tree or code revision is the same.

Only proceed if the complete preview is safe to disclose. A citation can
contain private source or logs. To send, repeat the command with
`--send --sha256 REVIEWED_SHA256` and the environment key described above.
The request contains the selected criterion, one citation and fixed decision
settings. The original verdict, job IDs, file paths, check output and other
rows are never added as fields. The digest covers the request bytes only.

### Eligibility and interpretation

- The run must have a single successful completion event for a multi-criterion
  evaluation, a matching session and an ordered checklist matching the effective
  Seed. Delegation receipts and single-criterion responses lack this contract.
- Stage 1 must have passed with at least one executed project command. A skipped
  check or a package for another criterion cannot establish that. An unverified
  evaluation or a failed command stays outside this example.
- Select a unique criterion and a nonblank citation of at most 2,000 characters.
  The example never truncates text or falls back to another citation.
- A Stage 2 citation is a model's report. Check the underlying artifact and
  test results, especially when the model omits relevant evidence.

| Original row | Bivia answer | Suggested review |
| --- | --- | --- |
| Passed | Conflicting | Reproduce the reported behavior before relying on the pass. |
| Failed | Consistent | Inspect the rejection reasons and evidence missing from this one excerpt. |
| Either | Abstained | Gather independent evidence. |
| Other combinations | Consistent or conflicting | No disagreement flagged. Verify the original sources. |

The example never changes approval, starts a retry or writes back a verdict.
Exit zero means the preview or advisory call succeeded, even for a conflict
or abstention. Never use it as an acceptance check. Invalid input and
transport errors exit nonzero.

The offline tests run a local command, substitute semantic responses,
connect a synthetic run to a real evaluation through
`enqueue_chained_evaluation` and `StartEvaluateHandler`, and mock outbound
calls. The run fixture starts at the execution handoff and needs no model key.

```sh
.venv/bin/python -m pytest tests/unit/examples/test_bivia*.py -q
```
