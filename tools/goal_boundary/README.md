# Generate Seed goal boundary

Run from the repository root with Python 3.12+ and the locked MCP 2.3.0 profile.

```sh
uv sync --frozen --group mcp-test
PYTHONPATH=src .venv/bin/python tools/goal_boundary/probe.py
.venv/bin/python -m pytest -q tests/unit/mcp/tools/test_session_goal_type.py
```

The probe validates all 14 requests against the schema returned by tools/list.
The schema declares session_context as an object without nested goal validation.
Each request goes to a direct GenerateSeedHandler and a separate production
server via the SDK stdio client. The server uses temporary interview state and
SQLite, with durable jobs disabled. Its PATH contains only a failing codex stub.
A Python audit hook rejects Internet socket creation in both processes.
No provider response or transport is simulated.

To replay the parent using the same probe and virtual environment, run from the
fix commit after syncing dependencies.

```sh
root=$PWD
base=$(mktemp -d)
git archive HEAD^ src | tar -x -C "$base"
(cd "$base" && PYTHONPATH=src "$root/.venv/bin/python" "$root/tools/goal_boundary/probe.py")
```

The parent exits with four mismatches. An object, a list, 7 and true become
Python-style text in the generated YAML on both paths. The fix returns the goal
gap question for each (printed as None). False, zero, null, empty and blank
strings continue to ask for the goal. Unicode and JSON-looking text remain
strings. The approved manifest preserves surrounding spaces and an embedded
newline. A mixed request and an object in the manifest both return
approval_required. The shared non-MCP builder remains outside this change.
