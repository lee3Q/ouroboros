# Coverage at cancellation boundaries

## Oracle fixed before running

Use the real EvaluationPipeline with only Stage 1 enabled and coverage as
the sole command (70% threshold). Each signal follows a flushed stdout
write. Hold the command and a same-group descendant at each barrier.
A signal proves emission, not that communicate() returned or parsing began.

* Cancel after 100%, after the conflicting Markdown 25%, or at the exit
  marker. Require CancelledError, no returned result or completion message.
  There is no cancelled EvaluationResult or cancellation token contract.
  Also probe a second cancellation during unwinding.
* Hold each barrier through the command deadline. Require executed=true,
  executed_fail, rejected, no score and no approval, with a timeout message.
* Release through clean exit. Conflicting reports must give executed=false,
  no_evidence, unverified, no score and no approval. A standalone completed
  100% report must pass. A standalone 25% plain report must fail the threshold.
  Sales tables with integer or equivalent decimal amounts are unrelated
  to coverage and should preserve the 100% result.
* Require the command reaped and no live descendant at return. Check before
  harness cleanup. Distinguish orphan zombie collection from killing a survivor.
  No guarantee is assumed for processes that leave the group, Windows, or
  cancellation requested after completion.

Apply the same target to all revisions. Report historical deviations separately
from the assertions for each snapshot. No model calls, simulated process
transport, or injected mechanical results.

## Reproduction

Use Linux with pidfds, procfs and Python 3.12. From the repository root,
fetch missing objects from the fork (origin) and the upstream PR (upstream).
The runner uses full object IDs, so a moved ref cannot silently replace a pin.

```sh
git fetch --no-tags origin refs/pull/14/head refs/heads/cloud-c4/14-table-boundaries refs/heads/cloud-c5/14-sales-decimals-0358
git fetch --no-tags upstream refs/pull/3137/head
uv sync --frozen --no-dev --no-install-project --python 3.12
. .venv/bin/activate
bash tests/conformance/cancel_evidence_0415/run.sh
```

Append one of `main`, `3137`, `14`, `C4`, `C5` to run just that snapshot.
Each interpreter loads an unmodified src archive. No combined revision is
implied. The command emits fixed report text, writes the signal file and
blocks on a Unix socket until released. Its child waits on a pipe and stays
alive even on unexpected EOF. The deadline starts in run_command. A timeout
case must first reach its named barrier and remain there. The second cancel
is queued on the next event loop turn, without controlling the internal
spawn or reap phase. PID file descriptors distinguish exit from reaping.
The probe acts as a subreaper for orphaned descendants. It checks the
pipeline completion event and reason on returns. Cancellation exposes only
an exception to this caller. No CLI, MCP, provider or event sink is exercised.

## Snapshot expectations

Each row uses an exit code of zero. The last two columns include a passing
plain TOTAL and a sales table whose bold total looks like Markdown coverage.

| Source | Plain 100% + Markdown 25% | Integer sales | Decimal sales |
| --- | --- | --- | --- |
| main and 3137 | approved | approved | approved |
| 14 | unverified | unverified | unverified |
| C4 | unverified | approved | unverified |
| C5 | unverified | approved | approved |

An exit status of zero from the runner means the snapshot expectations
matched. The first row misses the Markdown conflict. The second treats
both sales totals as potential coverage. C4 still refuses decimal amounts.
These are historical controls for the coverage parser. The cancellation
path never returns the partial report as a successful check.
