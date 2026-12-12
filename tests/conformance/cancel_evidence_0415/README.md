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
