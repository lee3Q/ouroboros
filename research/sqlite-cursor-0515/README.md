# SQLite execution cursor comparison

On 10,000 current-format events at 64 rows per page, median replay fell 9.1% (840 to 763 ms). On 100,000 mixed events at 2,001 per page it fell 5.7%. The change leaves the schema alone. Small replays and sparse page latency showed mixed results.

## What changed

The baseline is 1aab5dc8a5dbadbe9b5be8a42fc72f9094d9dfce, whose parent 88b334fc8c1e5346e89c01685e735c246d3845a1 introduced normalized ordering and bounds. The public fixture comes from 364da661cb4788411b506f53520d8710bbc64595. The three-row control includes the earlier 0a73acfb96435c7736d51ccd1001787252fc242d.

SQLAlchemy binds SQLite datetimes as 19 wall-clock characters plus six fractional digits and a decimal point. A bare second sorts below its padded equivalent. For any bound in a different second, padding preserves the comparison. Within that second, a bare value is strictly earlier than a positive fraction. Only a bound at zero microseconds needs an extra equality check. Include bare peers with larger IDs after the lower key. At the upper key, first exclude bare peers from strict earlier matches, then admit those with IDs at or below the bound. The sort still pads bare seconds in both directions. Unary plus on timestamp prevents a raw time index from competing with the existing selective path. All cursor values remain bound parameters.

The controls replay one row per page. Mixed precision returned 2/3 before normalization and 3/3 on both compared versions. Current format returned 3/3 throughout. The new unit test checks all 81 ordered pairs of optional bounds against independently sorted datetime/ID keys, including ties, fractional instants, filter distractors and linked scopes. It also checks untyped offset pagination.

## Paired observations

Python 3.12.14, SQLite 3.53.1, SQLAlchemy 2.0.48, aiosqlite 0.22.1, Linux. Each row uses six serial processes in AB BA AB order. A is the baseline. Replay is the median of three full runs per version. Each page shape pools 60 warm calls for nearest-rank p50/p95. Times are milliseconds. RSS is maximum process high-water in KiB including imports and oracle. VM counts are progress callbacks per 100 instructions for one deep typed query, outside timing.

| History / page | Replay A → B | Deep p50/p95 A → B | VM callbacks A → B | RSS A → B |
|---|---|---|---|---|
| 1k mixed / 201 | 19.04 → 19.12 | 1.21/1.38 → 1.17/1.46 | 239 → 181 | 100672 → 100604 |
| 10k current / 64 | 839.51 → 762.82 | 3.41/3.72 → 3.05/3.87 | 2184 → 1764 | 102064 → 103700 |
| 10k mixed / 2001 | 156.26 → 173.80 | 3.35/3.79 → 2.90/3.22 | 2353 → 1772 | 108912 → 108964 |
| 100k mixed / 2001 | 4203.30 → 3964.47 | 25.99/28.88 → 21.16/23.57 | 23485 → 17684 | 139748 → 139916 |
| 1k matches in 100k / 64 | 251.85 → 226.48 | 12.56/16.13 → 13.03/16.95 | 6674 → 6616 | 104640 → 104284 |

The read fixture uses migration 001, reverse insertion, ties across root, execution_id and parent_execution_id, and three additional decoys. Sparse adds 99,000 unrelated execution rows, half of the same type. Each observation runs real read-only EventStore queries and the production replay iterator. All matched complete ordered ID lists. Cancellation requested from SQLite progress callbacks surfaced and requery and quick_check passed. This does not measure immediate driver interruption. The deep query starts after the key at 90% and ends at the last key. Raw records include SQL, binds, plans and individual times for first, newest, deep and untyped calls.

Typed plans used ix_events_event_type and untyped reads used ix_events_aggregate_type_id. Both retained USE TEMP B-TREE FOR ORDER BY. The 100k untyped deep p50/p95 fell from 30.38/34.39 to 25.61/30.48. The 10k mixed replay median rose 11.2% despite lower deep VM work. Sparse deep p50 rose 3.7%. Three process observations cannot separate scheduling noise from materialization costs. Scope filtering still scans unrelated rows. No claim covers arbitrary timestamp encodings, concurrent writers or other SQLite versions.

## Writable files and index budget

Each lifecycle initializes twice, checks sqlite_master stability, reopens, verifies 10k mixed replay at 64 per page, commits 100 individual EventStore appends, closes, counts durable rows and checks integrity. Fresh files are seeded after schema creation. Upgrade files start populated from migration 001. Seed loads use sqlite3. Commit timings pool 300 calls per side. Initialization columns are separate three-run medians for first and repeated opens.

| File | Init/reopen ms A → B | Append p50/p95 ms A → B | Main bytes both | Event index bytes both |
|---|---|---|---:|---:|
| Upgrade | 24.34/6.66 → 23.15/6.90 | 0.562/0.791 → 0.592/1.068 | 3559424 | 2371584 |
| Fresh | 19.20/6.69 → 16.56/8.64 | 0.731/1.110 → 0.720/0.963 | 4546560 | 3358720 |

Both have the primary key, aggregate type, aggregate ID, aggregate pair, event type, timestamp and two picker indexes. Fresh files also have ix_events_agg_type_id_timestamp (929792 bytes). Neither version changes append code. The higher upgrade append tail warrants caution. After product operations, a disposable SQL-only probe built an event type, padded timestamp and ID index. It occupied 737280 bytes per file (20.7% upgrade, 16.2% fresh), with median build times around 4–5 ms. This measures index pages via dbstat, excluding journal and transient build space. A matching query would also need literal expression constants. The extra index would add maintenance to every append and still leave sparse scope filtering. No new index or migration is shipped. Candidate write amplification and production migration lock time remain unmeasured.

## Reproduce from the repository root

The three ancestors and the public fixture commit must be present locally. Only dependency installation needs package access. The short verification uses the standard library and replays recorded deep SQL against split ties.

```sh
d=research/sqlite-cursor-0515
python3 "$d/verify.py" "$d/results.jsonl" "$d/controls.jsonl"
uv sync --python 3.12.14 --frozen --no-install-project
bash "$d/run.sh" controls
bash "$d/run.sh" tests -q tests/unit/persistence/test_{execution_cursor_bounds,execution_related_event_type_index,execution_resume_sqlite,consensus_restore,sqlite_commit_boundary,event_store,schema}.py -k 'not process_interruption and not named_memory_store_preserves_identity_and_anchor_lifetime'
out=$(mktemp)
bash "$d/run.sh" > "$out"
python3 "$d/verify.py" "$out"
```

The pinned fixture isolates HOME and PATH, stubs model CLIs and denies subprocesses and external sockets through Python audit hooks before product imports. No provider or query transport is needed. Pytest's worktree registry lookup attempts a read-only Git subprocess, which stays blocked. The test wrapper checks that exact probe separately. Three tests requiring child processes are excluded. The selected suite includes real SQLite rollback and cancellation tests with injected commit failures. These guards operate at Python level.
