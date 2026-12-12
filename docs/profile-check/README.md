# Why the Claude SDK and MCP server need separate environments

Use two environments. The [standalone install](../../README.md) selects
`[mcp,tui]` with the `claude-cli` runtime. The CLI worker needs a separate
Claude executable for real work. Installing `[claude-cli]` adds no SDK or
executable. Keep ordinary SDK workflows in the SDK environment.

From a source checkout, in Bash with Python 3.12 and uv:

```bash
work=$(mktemp -d)
UV_PROJECT_ENVIRONMENT="$work/server" uv sync --locked --python 3.12 --no-dev --extra mcp --extra claude-cli
UV_PROJECT_ENVIRONMENT="$work/sdk" uv sync --locked --python 3.12 --no-dev --extra claude
# SDK console script: "$work/sdk/bin/ooo"
# For a host's stdio launch command, use the absolute server path:
# "$work/server/bin/ouroboros" mcp serve --runtime claude-cli
```

Both console scripts dispatch to `ouroboros.cli.entrypoint:main`. An inherited
SDK default can select an available executable at startup. With no executable
or configuration, bare `mcp serve` rejects that default. Select the runtime
explicitly for reproducible startup.

## Where the conflict lives

* [Project metadata](../../pyproject.toml) pins MCP 1.28.1 for `claude` and
  `claude-sdk` and MCP 2.3.0 for `mcp`. The `all` bundle includes `claude`.
  pip reports `ResolutionImpossible` for each combination with `mcp`.
  uv rejects each through `tool.uv.conflicts`. The two versions in
  [uv.lock](../../uv.lock) belong to separate resolutions.
* [Claude Agent SDK 0.2.176](https://pypi.org/pypi/claude-agent-sdk/0.2.176/json)
  declares `mcp>=1.23.0,<3.0.0`. Its `_internal/_mcp_compat.py` handles
  both majors. The upstream pair resolves successfully.
* [Ouroboros](../../src/ouroboros/package_profiles.py) detects **any** installed
  Claude Agent SDK alongside MCP 2. [Server startup](../../src/ouroboros/cli/commands/mcp.py)
  rejects that combination before runtime selection can fall back to a CLI.
  Changing dependency pins alone cannot make this a supported configuration.

## Offline runtime check

Measured on Linux x86-64, Python 3.12.14, uv 0.13.9 and pip 26.2.2.
The two revisions have identical packaging and startup guards.

| Environment | Explicit CLI runtime over real stdio | SDK retry on main → E1 |
|---|---|---|
| Server | JSON-RPC initialize succeeded on both revisions | SDK absent |
| SDK 0.2.176, Anthropic 2.3.0, MCP 1.28.1 | Exit 1, missing MCP v2 API | (0, 0, 0, None) → (12, 5, 17, 0.375) |
| Server plus upstream SDK and Anthropic packages | Exit 1, unsupported profiles | Same as SDK environment |

The tuple contains input, output, total tokens and synthetic cost in USD.
The retry fixture replaces `sdk.query` with two real SDK `ResultMessage`
objects. All 21 E1 type-contract cases passed in both SDK-bearing environments.
The probe runs `ooo interview --help` in each environment. Each server
process receives one initialize request and no tool calls.
A temporary HOME, restricted PATH, inert shell, CLI stubs and Python audit
hook isolate the child processes. Bare startup rejected the inherited SDK default with an empty PATH
directory. With CLI stubs visible it selected `claude-cli` and initialized
without executing the stub. The hook blocks even the background PyPI lookup and local `ps`
probe. This is a Python test guard, not an OS sandbox. No live query, other OS
or other Python version was tested here.

### Reproduce

Use the environments above in a fresh checkout of this documentation revision.
Run the following resolver probes separately. Each command in the loop is
expected to fail for a profile conflict. Inspect the two MCP pins in pip's
diagnostic and the declared conflicts in uv's diagnostic.

```bash
uv build --python 3.12 --wheel --out-dir "$work/dist"
wheel=$(echo "$work"/dist/*.whl)
for extra in claude claude-sdk all; do
  python3.12 -m pip install --ignore-installed --dry-run "$wheel[mcp,$extra]"
  uv sync --python 3.12 --locked --dry-run --no-dev --extra mcp --extra "$extra"
done
```

Fetch missing fixture objects from a remote containing the revisions below.
The CLI scripts use the installed editable main code. For E1, the probe puts
the detached source first on the Python import path. No build is needed for E1.

```bash
base=0a73acfb96435c7736d51ccd1001787252fc242d
e1=ed3a2faff6d51f5f5b89d967fe5c9f385fca8636
replay=b155d05ab44f6382268739a71437ec35d72c74d4
git fetch --no-tags origin "$base" "$e1" "$replay"
test "$(git rev-parse "$e1^")" = "$base" || exit 1
git worktree add --detach "$work/e1" "$e1"
git show "$replay:docs/public-replay/sdk.py" > "$work/sdk.py"
uv pip install --python "$work/sdk/bin/python" pytest==9.1.1 pytest-asyncio==1.4.1.post1
check=docs/profile-check/check.py
python3.12 "$check" "$work/server" server
python3.12 "$check" "$work/server" server --e1 "$work/e1"
python3.12 "$check" "$work/sdk" sdk --retry "$work/sdk.py"
python3.12 "$check" "$work/sdk" sdk --retry "$work/sdk.py" --e1 "$work/e1"
```

Optional negative control **only in the disposable server environment**.
Install the upstream distributions directly with dependency resolution enabled.
This leaves the Ouroboros SDK extra unselected. Restore the locked server
before using it again.

```bash
uv pip freeze --python "$work/sdk/bin/python" | grep -vE '^(mcp==|-e |ouroboros-ai)' > "$work/pins"
uv pip install --python "$work/server/bin/python" -c "$work/pins" \
  mcp==2.3.0 claude-agent-sdk==0.2.176 anthropic==2.3.0 pytest==9.1.1 pytest-asyncio==1.4.1.post1
uv pip check --python "$work/server/bin/python"
python3.12 "$check" "$work/server" mixed --retry "$work/sdk.py"
python3.12 "$check" "$work/server" mixed --retry "$work/sdk.py" --e1 "$work/e1"
UV_PROJECT_ENVIRONMENT="$work/server" uv sync --locked --python 3.12 --no-dev --extra mcp --extra claude-cli
```
