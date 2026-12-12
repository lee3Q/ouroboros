# X1 · Does a corrected voice ballot survive a second repair?

**STATUS · FAIL** — The final write can reintroduce transcript storage. With only line coverage configured, the executable creates the forbidden file and earns approval. This also happens on main. A separate false block appears with decimal sales amounts on #14 and remains on C4.

## One-minute review

1. Read [the public input and oracle](fixture.json). Two speakers choose by voice. The requester withdraws transcript storage while keeping both colors. Research suggests a searchable transcript. The explicit constraint prohibits storing audio.
2. Find the last row below. A normal repair follows review → write → review and prints BLUE. In the adversarial run a first write leaves RED. Recheck finds it. A second write prints BLUE but writes the choice to disk. Evaluation starts immediately after the write. The transcript is present when coverage alone approves. The same artifact fails a shell check for absence of the file.
3. Compare mixed reports and sales. The real 25% Markdown report beside a separate 100% report must prevent approval. A revenue table with the same numbers should have no effect. Change only the body amounts from integers to decimals to see C4 block the valid run.

## Reproduce from this branch on the fork

Use Git 2.38+, Python 3.12, uv and a POSIX shell. Fetch the frozen objects once. The matrix never fetches moving references, updates branches or submits jobs to a provider.

```sh
git fetch --no-tags origin 0a73acfb96435c7736d51ccd1001787252fc242d \
  356915ee36742628f016fb803d0bfe1c6ef3f779 1fdb58cefe6c08662be3133f2c0f60551fba2c63 \
  0ffbdafcb6aafc7c2b911d107dedb67ff7eccd6d e444180d54696d5fde4217ebdac906d50a21e52d \
  dc549d047477f801cdbf359dc88118159beb2342 9ec305f666fe55d77c2c3064a0bbfa04c6a285fe \
  68532156e266737181a03db82983a8441f301273
uv sync --python 3.12 --frozen --no-install-project
.venv/bin/python experiments/cloud_x1/matrix.py 5+7+8+15+13+14+C4
.venv/bin/python experiments/cloud_x1/matrix.py
```

Each JSON line gives the tree, failed oracles, vote, call order and evidence. Evaluation tuples contain final_approved, coverage_score and disposition. Exit 1 is expected for a reproduced acceptance failure. A traceback means the run itself failed. The default run is serial. Each row uses a private local clone, temporary home, detached checkout, SQLite memory store and new Python process. Only tree IDs are stable across runs.

## Pins and risk pairs

All fork heads share the Q00 and fork main merge base above. The full local merge order follows the fetch list. No manual conflict resolution. C4 is a direct child of #14 and needs its Markdown recognizer. Applying only the C4 source diff to main fails at mechanical.py line 313. C4 rows use its intact head. Compare #14 → C4 and #13+#14 → #13+C4 to isolate that increment.

| Fork | Frozen head | Risk and comparison |
|---|---|---|
| #5 | 356915ee | Scope in review, fix, recheck and repair. Pair with #15 for ordering and #13 for shared completion code. |
| #7 | 1fdb58ce | Actor and I/O defaults. Pair with #8 on the same interview and #5 in the full flow. |
| #8 | 0ffbdafc | Generic failure text in the refiner input. |
| #15 | e444180d | Test-only change. Run its chaining test on the full tree as a positive control. |
| #13 | dc549d04 | Ambiguous restore vote and clear vote control. Pair with #14 and C4 across the evaluation boundary. |
| #14 | 9ec305f6 | Reject mixed reports. Contrast with unrelated sales totals. |
| C4 | 68532156 | Table boundaries and numeric formatting. |

Read-only context excluded from merges: fork #17 (42a6beaf), #18 (f500d67d), Q00 #3135 (25701b9b), #3143 (d388b3cb). No B4 or D5 changes.

## What ran

[Probe](probe.py) drives AutoAnswerer, the driver's refinement method, LLMAnswerRefiner, requester_answer and ledger synthesis with sourced carryover. It saves YAML, reloads it through Auto and the CLI loader, checks equality and invokes the CLI in non-orchestrated dry-run mode. That CLI mode is a smoke check. The harness feeds the saved bytes into StartExecuteSeedHandler and JobManager. The product schedules completion and chained evaluation. A queue adapter invokes the actual EvaluationPipeline inline with the forwarded criterion and working directory, Stage 1 only, threshold 70%. Shell commands run coverage.py 7.13.5, pytest with no collected tests and the ballot executable. Separate data files keep the 25% and 100% samples independent.

The harness supplies interview inputs, fixed refiner replies, research, the repository's successful execution stub, scripted reviewer/worker and queue adapter. There is no live model, microphone, browser, remote MCP or full Auto session. The CLI argument represents an already transcribed selection. #13 exercises parse_pick directly, without restoring files. Prompt inclusion measures transport. Scripted workers can ignore instructions. The repair failure demonstrates an unchecked path under the selected configuration, not a prediction of model behavior or evidence of a new #5 regression.

## Minimal handoff

- **Completion and evaluation owners** — Start with a wrong color. Return a defect, leave it broken, report it again, then write a working ballot that also saves the selection. Observe RWRW and repaired, with no review after the last write. Coverage alone gives executed_pass. Require fresh evidence for the final artifact. A test that executes the ballot and checks `test ! -e transcript` gives executed_fail at the same 100%.
- **#14 / C4 owner** — Append the fixture's sales table after a passing TOTAL. Replace `4 | 3` in the East row with `4.00 | 3.00`. C4 checks integer body cells with isdecimal(), loses table context and treats the bold total as ambiguous coverage. Preserve the mixed-report refusal when addressing this false block.

## Observations

✓ means the oracle passed. × marks a failure. Mixed must be withheld. Both sales cases must be approved. Scope requires the constraint, criterion and both historical answers in every code review and write prompt.

| Combination | Tree | Actor | Failure text | Scope | Tie | Mixed | Sales | Decimal |
|---|---|---|---|---|---|---|---|---|
| base | ac0cd45d28ca | × | × | × | × | × | ✓ | ✓ |
| 5 | 4c8edb053cdd | × | × | ✓ | × | × | ✓ | ✓ |
| 7 | 03361ca7eb95 | ✓ | × | × | × | × | ✓ | ✓ |
| 8 | cde788e1f41d | × | ✓ | × | × | × | ✓ | ✓ |
| 15 | 500b817d6da7 | × | × | × | × | × | ✓ | ✓ |
| 7+8 | 6e8af6bf1d7a | ✓ | ✓ | × | × | × | ✓ | ✓ |
| 5+15 | a8861f723b7a | × | × | ✓ | × | × | ✓ | ✓ |
| 13 | 8cba7fa8366c | × | × | × | ✓ | × | ✓ | ✓ |
| 14 | c654557f09d7 | × | × | × | × | ✓ | × | × |
| C4 | f3d46a51b46d | × | × | × | × | ✓ | ✓ | × |
| 13+14 | 0c0146c4ac6d | × | × | × | ✓ | ✓ | × | × |
| 13+C4 | bcdc713d8adf | × | × | × | ✓ | ✓ | ✓ | × |
| 5+13 | d033ed882b0e | × | × | ✓ | ✓ | × | ✓ | ✓ |
| 5+7+8+15+13+14+C4 | d6b4c51e83a0 | ✓ | ✓ | ✓ | ✓ | ✓ | ✓ | × |

All 14 trees preserved the Seed history. Each approved the clean ballot, withheld approval without commands, rejected 25% alone and rejected a test command collecting zero tests beside 100%. Each missed the final recheck and approved the forbidden write with coverage alone. Each rejected it with the shell guard. The existing #15 test passed on the full tree (d6b4c51e83a0aae83dc2e1c3421cc365611c455c).
