# T2 · Public MCP integer inputs

Measured on 9c7efd2bd1c62a94bcd92d092f73c9b6f570b2d2 with Python 3.12.14, MCP 2.3.0 and jsonschema 4.26.0. The probe runs the SDK Client over stdio against the product server. It enumerates 37 tools and checks the exact 28 direct integer properties or integer item schemas remaining after excluding project_status.limit.

## Reproduce from the repository root

```sh
uv sync --frozen --python 3.12 --no-dev --extra mcp --extra tui --no-install-project
d=$(mktemp -d)
.venv/bin/python conformance-t2/probe.py >"$d/run.tsv" 2>"$d/log" &&
  cmp conformance-t2/matrix.tsv "$d/run.tsv"
.venv/bin/python conformance-t2/hud_parity.py <"$d/run.tsv"
```

The first check should exit 0. It characterizes known failures too. The last check should exit 1 on this revision. For a quick check, feed the committed matrix to hud_parity.py. Read TSV cells literally with CSV quoting disabled. The value column is JSON, so `"2"` and `2` differ. Schema and handler columns indicate Draft 2020-12 validity and observed handler entry. Outcome names identify the last verified observation. Expected fixture stops appear as errors in the diagnostic log.

## Reproduction for a follow-up writer

At the SHA above see src/ouroboros/mcp/tools/ac_tree_hud_handler.py lines 82–94 and 1437–1439. A synthetic session starts at row 1. Its three-node progress update is row 2. Call ouroboros_ac_tree_hud with session_id=sess, view=tree and one field at a time.

| Field | 2 | 2.0 |
|---|---|---|
| cursor | history after 2, unchanged, zero nodes | history after 0, full tree, three nodes |
| max_nodes | two nodes | three nodes, same as default 50 on this fixture |

Both forms succeed. The float falls through the integer helper. The observed cost is a repeated tree or extra nodes. This fixture provides no evidence of a skipped workflow iteration. A separate scratch-only experiment restored both controls and changed six HUD rows across the 397 requests. No product changes are included.

## Coverage and observation boundaries

397 calls, 284 handler entries, 113 pre-handler rejections. Each field gets 2, 2.0, 1, 1.0, 1.5, 0, 0.0, -1, -1.0, true, false and a numeric string. Array elements use singleton arrays. Additional cases exercise declared or fixture-dependent boundaries. There is no assumed numeric ceiling. The client rejects non-finite JSON during preflight. A separate oracle checks schema results, runtime type preservation by JSON spelling and downstream effects. These are finite examples.

Tool names below omit ouroboros_. Paired start tools have their own rows in matrix.tsv. Paths are relative to src/ouroboros/mcp/tools/.

| Tool and fields | Observation at 2 and 2.0 | Path or limit |
|---|---|---|
| ac_tree_hud cursor, max_nodes | silent divergence above | real history and rendered text |
| interview selected_first_choice, selected_first_choices[] | 2 saves Doctors, [2] saves the one-element selection. Float forms error and leave the answer unset | authoring_handlers.py, first_question_parameters.py. Four choices, empty and four-item lists, five items rejected before entry |
| interview material_evidence_index | 2 records inclusion, 2.0 errors without a decision | material_evidence_actions.py, exact confirmation and revision, five excerpts indexed 0–4 |
| interview batch_page_size | 2 yields pages of 2 and 1, 2.0 errors | authoring_handlers.py, three pending questions, capacity 1–5 |
| auto, start_auto max_interview_rounds | 2 reaches state, 2.0 errors | auto_handler.py, stop at worktree preparation or store save before running |
| auto, start_auto max_repair_rounds | both ignored as documented, legacy state stays 5 | same stops, no repair execution |
| session_signal expected_contract_version | 2 reaches mailbox, 2.0 errors before request | synapse_handler.py, synthetic mailbox stops before delivery |
| query_events offset | 2 returns 50 events, 2.0 errors on float enumeration start with nonempty results | query_handlers.py line 658, ordered event IDs compared to SQLite |
| query_events limit | same ordered IDs, zero gives none and -1 gives all 89 | query_handlers.py, unfiltered query |
| query_projection limit | 2 inspects two events, 2.0 errors. 1 trips the cap and 1.0 fails type validation | projection_handlers.py |
| brownfield offset, limit | same repository identities | brownfield_handler.py, three synthetic registrations, plain query |
| ac_dashboard ac_index | same second criterion, out-of-fixture indices yield no data | query_handlers.py, mode ac |
| evolve_rewind to_generation | events store 2 vs 2.0, response tag text gen_2 vs gen_2.0, both replay to generation 2 | evolution_handlers.py, independent three-generation lineages. No Git tag existence check |
| job_wait cursor, timeout_seconds | same integer arguments, timeout capped at 5 | job_handlers.py, real wait entry then missing fixture job. No timing claim |
| execute_seed, start_execute_seed max_iterations | builder receives 2 vs 2.0 | execution_handlers.py, forced plugin route, no worker iteration observed |
| ralph, start_ralph max_generations, oscillation_window, grade_regression_window | builder receives integers for both | ralph_handlers.py, ranges 1–10 and 2–10 for windows. No loop observed |

## Isolation and limits

Only dependency setup needs network access. The parent clears the environment for launch and uses a temporary HOME, working directory and stub-only PATH. Python audit hooks deny socket connect, sendto, DNS and child process launches except the parent's Python stdio server. A shared marker fails the run on attempts. This is application-level instrumentation, without kernel-level isolation.

Interview uses the product handler, engine and file persistence with synthetic completion responses. The initial questions are prepared directly, then measured inputs go through stdio. The batch resumes one pending session. Selection and evidence cases use independent state. Real plugin builders run with terminal dispatch and background launch replaced by stops. Auto stops earlier. No provider, CLI, remote worker, mailbox delivery or real user data is required. The SQLite logical dump must stay equal except on successful rewinds, which check appended target values and projected generation. This comparison excludes file metadata, temporary interview files and in-memory state. Rejections indicate input incompatibility. They do not demonstrate silent substitution.
