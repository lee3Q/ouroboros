# Offline SDK and MCP 2 stdio experiment

The original split in #1928 protected an SDK requiring MCP 1. The installed
0.2.176 wheel declares mcp>=1.23.0,<3.0.0. Keep the old profiles and
their conflicts. Only the following exact set is eligible for the experiment.

| Distribution | Required version |
| --- | --- |
| claude-agent-sdk | 0.2.176 |
| anthropic | 2.3.0 |
| mcp | 2.3.0 |

Use the sdk-mcp2 extra. Python does not record which extras were requested.
The server checks the distributions and requires both explicit switches
on each invocation, even for a manually assembled equivalent environment.
The launch form is `ouroboros mcp serve --runtime claude-sdk --experimental-sdk-mcp2`.
Keep stdio and omit runtime profiles and LLM overrides. Ordinary startup,
setup and doctor retain the original mixed-environment rejection.
The experiment makes no change to provider or interview behavior.

## Reproduce on Linux with Python 3.12 and uv

Use the checkout root. Dependency installation needs network access on a
cold cache. Only the check scripts run the product. Run them without -O.

```bash
set -eu
lab=$(mktemp -d)
check=tests/compat_mcp2/check.py
for profile in base sdk server joint; do
  case "$profile" in
    base) set -- ;;
    sdk) set -- --extra claude ;;
    server) set -- --extra mcp --extra claude-cli ;;
    joint) set -- --extra sdk-mcp2 ;;
  esac
  UV_PROJECT_ENVIRONMENT="$lab/$profile" uv sync --locked --python 3.12 "$@"
  uv pip check --python "$lab/$profile/bin/python"
done
for extra in claude-cli claude-sdk all; do
  UV_PROJECT_ENVIRONMENT="$lab/$extra" uv sync --locked --python 3.12 --no-dev --extra "$extra"
  uv pip check --python "$lab/$extra/bin/python"
done
for legacy in claude claude-sdk all; do
  for modern in mcp sdk-mcp2; do
    if uv sync --locked --dry-run --extra "$legacy" --extra "$modern" >"$lab/conflict" 2>&1; then
      exit 1
    fi
    grep 'declared conflicts' "$lab/conflict"
  done
done
uv venv --python 3.12 "$lab/mcp1"
uv pip install --python "$lab/mcp1/bin/python" -e . mcp==1.28.1
uv venv --python 3.12 "$lab/wrong"
uv pip install --python "$lab/wrong/bin/python" -e '.[mcp]' anthropic==2.3.0 claude-agent-sdk==0.2.177
for profile in base mcp1 sdk server joint wrong; do
  "$lab/$profile/bin/python" "$check" "$profile"
done
"$lab/server/bin/python" "$check" units
for profile in sdk joint; do
  "$lab/$profile/bin/python" "$check" contracts
done
```

To repeat the original rejection, export the parent commit into a fresh
directory while keeping this fixture in the current checkout.

```bash
git worktree add --detach "$lab/parent" ed3a2faff6d51f5f5b89d967fe5c9f385fca8636
uv venv --python 3.12 "$lab/before"
uv pip install --python "$lab/before/bin/python" -e "$lab/parent[mcp]" anthropic==2.3.0 claude-agent-sdk==0.2.176
"$lab/before/bin/python" "$check" before
```

## Evidence and limits

* The original mixed profile exits 1 for bare serve, explicit SDK and CLI.
  Those controls still fail. With consent, the real Ouroboros client starts
  the installed server, lists tools, calls ouroboros_query_events against
  an empty local store and disconnects. A passive profiler checks the
  resolved and execute backends. The ordinary server uses claude_mcp.
* The separate ClaudeSDKClient check injects a Python child via cli_path.
  The child drives the control protocol over real SDK subprocess pipes.
  Public create_sdk_mcp_server and tool build the echo server. A profiler
  observes the private compatibility layer without modifying it. Cancellation
  interrupts the waiting callback, returns 0 on MCP 1 or -32800 on MCP 2,
  permits another call and ends with stdin EOF.
* Each probe uses a temporary home, stripped environment, restricted PATH
  and Python audit hooks inherited by the children. Unexpected process or
  network attempts fail the check. The ps and package update probes may be
  denied. These guards apply to Python audit events only.
* The existing SDK type tests substitute query. The interview tests exercise
  CLI wiring with test doubles. The client smoke uses a local read-only tool.
  No live workflow, model choice, external agent, authentication, billing or
  provider response is exercised. Neither use of the SDK bridge by a real
  model nor support for other versions, network transports or platforms
  follows from this check. The manual scripts are outside pytest discovery.
