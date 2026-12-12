# HUD integer parity

The MCP HUD handler now interprets an integral JSON float as the corresponding
integer for cursor and max_nodes. The general event-data coercion helper stays
unchanged. On a three-node tree at row 2, cursor 2.0 previously repeated all
three nodes and now returns the unchanged message, like 2. A max_nodes budget
of 2.0 previously displayed three labels and now displays the first two, like 2.
This measures repeated or additional content within one session. It does not
establish unauthorized access or a missed workflow iteration.

## Reproduce

Run from this checkout on Linux with libseccomp.so.2, GNU sed and Python 3.12.
Fetch the pinned objects if missing and install dependencies before running the
offline checks. The replay takes temporary copies of the fixture and baseline.

```sh
git fetch --no-tags origin 9c7efd2bd1c62a94bcd92d092f73c9b6f570b2d2 2335f0bc0eb1867f4cfa7c5a363e4732fb09a88c
uv sync --frozen --python 3.12 --extra mcp --extra tui --no-install-project
.venv/bin/python conformance-t3/offline.py .venv/bin/pytest -q tests/unit/mcp/tools/test_ac_tree_hud*.py tests/unit/mcp/tools/test_definitions.py::TestEntryToolRoutingContracts::test_ac_tree_hud_definition_has_expected_params
log=$(mktemp)
bash conformance-t3/replay.sh 2>"$log"
```

The replay expects the original parity check to exit 1 and the repaired check
to exit 0. T1 must reproduce the committed T2 TSV exactly. For the repaired
run, only the temporary probe's HUD expectation changes, after its wire and
schema checks. A separate byte comparison requires 391 identical rows and
exactly these six outcome changes from cursor-0/nodes-3.

| Field | JSON input | History cursor | Visible nodes |
| --- | --- | --- | --- |
| cursor | 1.0 | 1 | 3 |
| cursor | 2.0 | 2 | 0 |
| max_nodes | -1.0, 0.0, 1.0 | 0 | 1 |
| max_nodes | 2.0 | 0 | 2 |

## Evidence and limits

* The independent delta check runs 33 calls through the MCP SDK Client,
  stdio server, handler, real history and renderer on synthetic SQLite events.
  It compares 18 integer/default controls byte for byte against T1. Wrappers
  observe handler arguments, internal metadata and renderer budget. The SDK
  response is checked separately for exact label order and unchanged text.
  Internal metadata is not assumed to reach the wire.
* The fixture fixes row IDs and expected labels independently of product
  helpers. An unrelated execution at row 3 must leave cursor 2 unchanged.
  Row 4 changes labels, polling again returns none, and an identical update
  at row 5 advances the cursor without rendering. Event rows must remain
  identical across each read.
* A synthetic row at 9007199254740993 distinguishes the exact integer from
  9007199254740993.0, already rounded down by binary64 parsing before the SDK
  call. Only the received numeric value can be honored. At 2**63 both cursor
  forms retain SQLite's overflow warning with a successful tool response.
  The same large node budget is passed through. No ceiling was added.
* T2 covers schema rejection of booleans, numeric strings and fractions.
  Nonfinite values are outside JSON and tested only at helper level.
  Defaults remain 0 and 50 and minimums remain 0 and 1 respectively.
* The offline launcher clears credentials, supplies CLI traps, applies Python
  audit checks and denies creation of non-Unix sockets via inherited seccomp.
  T2 adds its own child guards, synthetic Interview completions and dispatch
  stops. Only the HUD path is under repair. Neither probe needs a live provider.
  Expected fixture stops and overflow traces appear on stderr.
