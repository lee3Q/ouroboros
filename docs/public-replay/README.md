# Replay interview to Seed

Use Linux with Bash, coreutils, Git, uv and Python 3.12 (uv can provision
Python). Allow Git and package downloads, a writable uv cache and an executable
temporary directory. From the root of a clone of this fork with its original
`origin`, run one command, without activating a virtual environment.

```bash
bash docs/public-replay/run.sh
```

The script fetches the pinned fork commit and checks that its immediate parent
is the public main snapshot. Both run in fresh detached checkouts. It prints
the temporary directory and leaves it available for inspection. Look for
`PASS both pins`. For a quick review, compare `run-{main,pr}/saved.yaml`
(goal, interview ID and ambiguity, ignoring generated IDs and times), `trace`
and `wire` there. On failure check the corresponding `*.err` files.

| Revision | MCP 2 round trip | Separate SDK retry (input, output, total, synthetic USD) |
| --- | --- | --- |
| main `0a73acfb96435c7736d51ccd1001787252fc242d` | passed | 0, 0, 0, absent |
| #20 `ed3a2faff6d51f5f5b89d967fe5c9f385fca8636` | passed | 12, 5, 17, 0.375 |

## What the checks cover

- Follow [source installation and profiles](../getting-started.md) with
  `uv sync --locked --python 3.12 --no-dev`. Base alone rejects MCP startup
  (missing v2 API). Add `--extra mcp` for stdio. The separate
  `--extra claude` environment uses MCP 1.x. uv rejects combining both extras.
- The installed `ouroboros mcp serve --runtime claude-cli --llm-backend claude_code`
  uses default stdio. The [CLI reference](../cli-reference.md) distinguishes
  these flags correctly. Reusing `claude-cli` as the LLM backend fails parsing.
  The harness gives each revision a fresh HOME and working directory outside
  the checkout, passes that directory as interview `cwd`, and sets PATH to
  find the fixture and installed commands. No model key or project config is
  supplied. Telemetry is disabled.
- The MCP SDK client initializes, lists tools, validates arguments against
  their input schemas and calls the server. `tee` copies raw stdout unchanged.
  Every line must parse as JSON-RPC 2.0. Keep stderr separate.
  Only the provider executable `claude` supplies fixed replies, including
  [extraction text](seed.txt). The CLI adapter, scoring, interview storage
  and generation run normally. After one answer an open question blocks
  generation at 0.21. Four answers close the interview at 0.03 without force.
  The client leaves approval gates unclaimed and checks the warning. It parses
  the returned YAML with `Seed.from_dict`, calls `save_seed_sync` and
  `load_seed`, then checks equality. The server returns YAML to the client.
- The separate SDK probe replaces only `claude_agent_sdk.query` with two
  terminal messages (prose then JSON). It exercises the adapter retry and
  accounting change in #20. MCP 2 never runs that SDK path. This replay
  covers neither live provider behavior or billing nor project execution,
  human approvals or combined changes from other pull requests.
