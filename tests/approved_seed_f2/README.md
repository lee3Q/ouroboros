# Approved Seed experiment

**Hold rollout.** A complete host review prevents additive carryover at generation.
The base completion path still omits constraints after the runner. No real approvals.

## API boundary

A local host retaining the original interview and review sheet can opt in on
ouroboros_generate_seed. Submit only session_id, both client_gates and the
approval_manifest object. See [a runnable request](replay.py) and
[negative controls](../unit/mcp/tools/test_approval_manifest.py).
The generic MCP parameter exposes an object. Runtime validation enforces v1.

- Obtain snapshot via approval_manifest.digest on the loaded InterviewState.
  SHA256 uses model_dump(mode="json"), sorted compact JSON with default ASCII
  escaping, then UTF-8. No remote digest endpoint or automatic skill wiring.
- Archive the exact initial context if nonempty and each answer as history
  with source_id initial or round.N, decision archive. Keep the full sheet
  outside the Seed, including pending/rejected text. The server reads the
  original state without saving. Only a successful sheet digest is returned
  in metadata. This experiment provides no separate server audit store.
- For each host.* source include slot, kind, text, decision. Use one slot per
  exclusive choice. Explicitly approve one goal, one or more criteria, every
  compatible constraint and any desired experience. Confirm the exact
  approved_constraint_count, including zero, and human_decision approve_complete.
  Classify withdrawals and rejections separately. Partial changes need explicit
  replacement wording. Pending entries, conflicting approvals in a slot,
  unsupported sources, incomplete evidence and stale snapshots hold.
- The host attests to identity, complete coverage of external decisions and
  semantic consistency across slots. A false attestation can introduce obligations.
  No interpretation of synonyms, recency, or partial edits. Approval of a
  history or assumption row is invalid. A fresh explicit decision can reuse text.
- Requires completed server interview with stored ambiguity <= 0.2 and no
  pending batch, unresolved readiness blockers, references, inline material
  or proposed opening. No force, plugin dispatch, caller score, session_context
  or approved_constraints. Generation bypasses model extraction. It constructs
  a minimal Seed with matching sourced_scope. Rich generated fields and
  repository context are not carried over. Without approved experience
  completion may skip. Without the manifest legacy generation remains additive.

## File verdicts

| Scenario | Raw #5 / #19 | Raw + quotes #19 | F2 base | F2 #5 / #19 |
|---|---|---|---|---|
| plain | pass / pass | pass | fail | pass / pass |
| withdraw | fail / fail | fail | fail | pass / pass |
| replace | fail / fail | fail | fail | pass / pass |
| restore | pass / pass | pass | fail | pass / pass |
| alias | fail / fail | fail | fail | pass / pass |
| partial | fail / fail | fail | fail | pass / pass |
| unclear, unsigned | external hold | external hold | handler hold | no Seed |
| fresh | — | — | fail | pass / pass |

The original D5 report and all 48 P2 paths (234 calls, 16 file failures)
must match the pinned evidence exactly. The other four failures are #5 ledger.
History labels leave old Constraints binding in four of six #19 quote paths.
The D5 conflict holds, then a separate hypothetical choice produces seven
constraints. The #3135 integration contract and coordinator prompt are checked
in isolation for the seven badge Seeds and the exporter. Its 4000-character
clipping remains. Branches are never combined.

F2 uses actual disk reads, handler, YAML round-trip, runner prompt builders
and complete_after_run with injected runtime. The unchanged P2 script supplies
a generated Seed double for the original path, synthetic run result, scripted
review and literal first-value file worker. It drops fields absent from the
prompt. F2 passes its actual generated Seed without patching scope. Across
21 traces, the runner gets the approved constraints. Base review, fix,
recheck and repair omit them. The file loses even sync=offline. All 21
record repaired without a subsequent verdict. Different downstream pins
explain the difference. No end-to-end model, runtime or integration verdict.

Two independent workers each saw only one fresh repair packet and prior
file. The base output lacked sync and trim. The #19 output retained both.
The #5 packet has the same digest as #19. [Frozen responses](blind.json)
are replayed against packet hashes, with no new worker calls. No rate estimate.

## Reproduce on Linux with Python 3.12 and libseccomp.so.2

From the experiment checkout, fetch missing public objects before offline tests.
The fork remote is origin. Obtain the #3135 object from the upstream PR head
if absent. The exact pinned hashes are in replay.sh and the P2 run.sh.

```bash
git fetch --no-tags origin cloud-rd/d/preflight-d5 cloud-p2/approved-history-flow-0410 cloud-rd/b/expected-scope b4/auto-reapproval-20261213
uv sync --python 3.12 --frozen --group dev
guard=tests/approved_seed_f2/offline.py
.venv/bin/python "$guard" python -m pytest -q tests/unit/mcp/tools/test_{approval_manifest,approved_seed_constraints,generate_seed_force_flag,interview_reopen_seed_ready}.py tests/unit/orchestrator/test_capabilities.py::test_seed_capability_exposes_approved_handoff_without_requiring_it
.venv/bin/python "$guard" bash tests/approved_seed_f2/replay.sh
```

The wrapper uses a clean child environment, PATH traps and seccomp denial
of socket and connect. Local socketpair remains available for asyncio.
The first printed directory contains out/ with per-case review sheets,
Seed YAML, contract prompts and full stage JSON. Inspect fresh/current-F2.json
and fresh/19-F2.json under out/ alongside the original P2 evidence/matrix.md
in experiments/p2-0410. Known negative results are asserted.
