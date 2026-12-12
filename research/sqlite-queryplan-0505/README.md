# SQLite execution replay under mixed timestamp precision

Keep N1's correctness fix. Budget for extra CPU on long histories. On the same 10,000 current-format rows with a production page size of 64, median replay rose from 741.065 to 846.638 ms (+14.2%). Both returned all rows. No new sort appeared in the plan. Repeated timestamp expressions in cursor filtering explain most of the extra SQLite instructions in the deep-page control.

## Reproduce from repository root

Use Linux, GNU tar, Python 3.12.14 linked with SQLite 3.53.1, and uv. The two commits must be present locally. Only the first command downloads dependencies. The lockfile is unchanged between the inputs.

```sh
uv sync --python 3.12.14 --frozen --no-dev --no-install-project
d=research/sqlite-queryplan-0505
# Short review of the recorded data, page oracles and SQL experiments
PYTHONPATH=src .venv/bin/python -B "$d/verify.py" "$d/results.jsonl"
# Full rerun, creating temporary archives of both revisions
out=$(mktemp)
bash "$d/run.sh" > "$out"
PYTHONPATH=src .venv/bin/python -B "$d/verify.py" "$out"
```

Parent `0a73acfb96435c7736d51ccd1001787252fc242d` and N1 `88b334fc8c1e5346e89c01685e735c246d3845a1` use aiosqlite 0.22.1 and SQLAlchemy 2.0.48. Each process gets a fresh file seeded via sqlite3 and migration `001_initial.sql`, a read-only EventStore and a local temporary HOME. Test-only PATH stubs reject model CLIs. A Python audit hook rejects subprocess launches and network sockets before product imports. No blocked attempt was recorded. No provider or query transport is needed. This is a Python-level guard, not an OS sandbox.

## Source and oracle

* `src/ouroboros/persistence/event_store.py`, method `query_execution_related_events`, selects execution aggregates matching the root ID or JSON execution_id or parent_execution_id. With an event type, unary plus on aggregate_type favors the event_type index. N1 converts 19-character timestamps to six-place text by appending .000000 in ORDER BY and both bounds. The parent compares raw text. SQLite sorts a bare second before its fractional representation, even when the instants coincide. Once a datetime cursor binds six digits, remaining bare-second peers can fall below it.
* `src/ouroboros/orchestrator/execution_event_replay.py` takes the newest (timestamp,id) as an inclusive high-water key, then walks ascending pages with an exclusive lower key. Route pause recovery in runner.py and parallel_executor.py uses 64-row pages. Missing events can change reconstructed pause history. Repeated selection and sorting delays recovery even with small result pages.
* The fixture inserts descending IDs across root and both linked scopes, plus three scope/type distractors. Every ten mixed rows share one second. Four bare and four .000000 rows tie, followed by .000001 and .000002. Independently parse datetimes and sort with IDs. Check complete replay, duplicates, missing IDs, descending top 50, a one-peer interval, equal bounds returning empty, and repeated identical calls. The verifier replays captured SQL against fresh files for first, latest and deep page membership. Three-row page-one controls returned 1→3 whole, 2→3 mixed and 3→3 current. No duplicate IDs were observed.
* Every large observation rejects a descending cursor, cancels an actual in-flight query from a SQLite progress callback, observes CancelledError, successfully requeries the same store and passes quick_check. The callback requests task cancellation and returns zero. This does not establish immediate SQLite interruption, write rollback or crash safety.

## Results

Each cell shows parent → N1. Replay is the median of three fresh processes per revision in AB BA AB order. Per-page times are nearest-rank p50/p95 in ms pooled over 3 × 20 warm calls per shape, after replay and a reference call. The deep query starts just after zero-based index floor(0.9 × N), through the final key, limit 50. First uses the same upper bound. Raw JSONL contains all times, SQL, bind values, plans and VM progress counts.

| Rows / replay page | Missing | Replay ms | First p50/p95 | Deep p50/p95 | Peak RSS KiB | DB bytes each |
|---|---|---|---|---|---|---|
| 1k / 201 | 6 → 0 | 19.215 → 20.543 | 1.378/1.721 → 1.762/2.271 | 1.179/1.397 → 1.453/1.645 | 100648 → 100548 | 311296 |
| 10k / 2001 | 6 → 0 | 155.288 → 169.499 | 5.941/6.427 → 6.793/8.205 | 3.243/3.622 → 3.505/3.944 | 109484 → 109340 | 2998272 |
| 100k / 2001 | 76 → 0 | 4194.011 → 4576.425 | 49.822/64.206 → 57.304/62.842 | 23.738/40.742 → 26.786/29.242 | 139724 → 140472 | 30539776 |
| 10k current / 64 | 0 → 0 | 741.065 → 846.638 | 5.114/5.453 → 6.051/6.530 | 3.014/3.281 → 3.334/3.803 | 103988 → 103524 | 3076096 |

Mixed replay compares different returned populations. Odd page sizes split ties. Parent misses are deterministic for those specific boundaries. Peak RSS is the largest process high-water mark including imports, oracle and accumulated IDs. Disk is the committed main file size. Some 100k runs shared CPU with a separate local read experiment. Tail latency varied, and the 100k deep p95 decreased. The separate 64-row control used serial processes.

## Query plans and attribution

The SQLAlchemy before_cursor_execute hook captures SQL and parameters. sqlite3 runs EXPLAIN QUERY PLAN and separately counts progress callbacks every 100 VM instructions outside the timed path. Both versions show SEARCH events USING INDEX ix_events_event_type (event_type=?) for typed calls and ix_events_aggregate_type_id (aggregate_type=?) for untyped deep calls. Both show USE TEMP B-TREE FOR ORDER BY. Neither uses ix_events_timestamp for ordering. The initial schema lacks the extra aggregate_type, aggregate_id, timestamp composite of current schema.py. No ANALYZE was run.

At 100k, typed newest p50/p95 was 15.839/18.704 → 19.814/28.758 ms. Untyped deep was 32.827/35.924 → 32.046/34.897 ms. Typed deep callbacks increased from 15403 to 23485. To separate causes, verify.py swaps just the captured WHERE or ORDER BY sections and their bind lists on 10k deep pages. These are diagnostic SQL runs outside the EventStore path.

| WHERE / ORDER BY | Current callbacks | Mixed callbacks | Mixed expected IDs 9001–9050 |
|---|---|---|---|
| parent / parent | 1544 | 1543 | fail |
| parent / N1 | 1584 | 1591 | fail |
| N1 / parent | 2144 | 2305 | fail |
| N1 / N1 | 2184 | 2353 | pass |

All current variants return the same ordered IDs. Of 640 extra callbacks there, 600 come from changing the predicates alone and 40 from ordering alone. This measures VM work, not a decomposition of elapsed milliseconds. Reverting either normalization breaks the mixed oracle.

The data are dense, single-type and static. Sparse histories, other timestamp encodings, concurrent appends, cold caches, current-schema planning, writes and remote service latency remain unmeasured. The 100k run and equal-output control already distinguish the plans and costs, so a million-row run was omitted.
