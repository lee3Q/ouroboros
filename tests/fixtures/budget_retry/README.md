# Interview retry and cost observations

Run from the repository root with Python 3.12, uv and the three Git objects
listed in run.sh. Fetch missing objects from a remote containing the referenced
commits before running. Installation may download packages.

```sh
uv sync --frozen --extra claude --group dev --no-install-project
sh tests/fixtures/budget_retry/run.sh
```

The runner extracts each pinned source tree into temporary storage. Each probe
starts with an empty environment, replaces PATH with refusal stubs and installs
a Python audit hook before product imports. The hook rejects process launches
and network operations and fails the run on observed attempts. This is a test
precaution, not a sandbox for untrusted native code.

The only transport replacement is the SDK query stream. The actual
InterviewEngine.ask_next_question, ClaudeCodeAdapter.complete, transient
retry loop, exception conversion and asyncio task cancellation run locally.
The probe injects SDK message objects with synthetic amounts. It does not
exercise a live service, the CLI fallback or a substitute budget controller.

| Source | Error after terminal report | Interview ledger |
| --- | --- | --- |
| 0a73acfb | No amount or usage in ProviderError.details | Absent |
| ed3a2faf | 0.125 USD and 4 tokens | Absent |
| 56031c30 | 0.125 USD and 4 tokens | Error included in known sum |

Each revision makes 14 synthetic query attempts. The injected stream interruption
can produce an expected logged traceback. Check the exit status and three
summary lines. The ledger column in the output covers the first interview.

- A transient failure with a repeated terminal frame and a successful retry
  each report 0.0625 USD. The third revision records one returned result
  worth 0.125 and 8 tokens. Replaying that event leaves the count unchanged.
- The next call fails after reporting 0.125. The known sum reaches 0.25.
  A reported zero leaves the unknown flag clear. A missing amount sets it.
  A further 0.0625 brings the known sum to 0.3125.
- Cancelling the pending task after a 0.5 frame propagates cancellation.
  No result returns to the ledger and the amount is absent. Another question
  succeeds. After complete_interview, a question with initial context fails
  validation before dispatch.
- Three fresh interviews report the adjacent floats below and above 0.25
  and the exact value. All allow a second query. The number is a comparison
  point only. There is no USD limit argument on this path.

No BudgetGuard or CostTracker implementation was found in these snapshots.
WorkflowStateTracker._update_cost_estimate derives a display estimate from
character counts. Evolution provider_usage tracks token evidence separately.
The draft in docs/rfc/frugality-control-loop.md explicitly excludes hard caps.
The later interview ledger records returned completions, including errors.
These observations establish neither spend enforcement nor billing semantics
for cancellation, missing prices or duplicate deliveries across calls.
