#!/usr/bin/env bash
set -euo pipefail
here=$(cd "$(dirname "$0")" && pwd)
origin=$(git -C "$here" remote get-url origin)
main=0a73acfb96435c7736d51ccd1001787252fc242d
pr=ed3a2faff6d51f5f5b89d967fe5c9f385fca8636
root=$(mktemp -d)
root=$(cd "$root" && pwd -P)
echo "Replay directory: $root"
cd "$root"
git init -q pr
git -C pr fetch -q --depth=2 "$origin" "$pr"
git -C pr checkout -q --detach "$pr"
test "$(git -C pr rev-parse HEAD^)" = "$main"
git -C pr worktree add -q --detach ../main "$main"
for label in main pr; do
    cd "$root/$label"
    echo "$label $(git rev-parse HEAD)"
    run=$root/run-$label
    mkdir -p "$run/home"
    install_profile() {
        UV_PROJECT_ENVIRONMENT="$root/$label-$1" uv sync -q --locked --python 3.12 --no-dev "${@:2}"
    }
    if [[ $label == main ]]; then
        install_profile base
        if env -i OUROBOROS_TELEMETRY=0 HOME="$run/home" PATH=/usr/bin:/bin "$root/main-base/bin/ouroboros" mcp serve --runtime claude-cli </dev/null >"$run/base.out" 2>"$run/base.err"; then
            exit 1
        fi
        grep -q 'MCP SDK v2 server API unavailable' "$run/base.err"
        echo 'Base profile rejected as expected'
    fi
    install_profile mcp --extra mcp
    install_profile sdk --extra claude
    cd "$run"
    python_mcp=$root/$label-mcp/bin
    if env -i OUROBOROS_TELEMETRY=0 HOME="$run/home" PATH="$python_mcp:/usr/bin:/bin" ouroboros mcp serve --runtime claude-cli --llm-backend claude-cli </dev/null >args.out 2>args.err; then
        exit 1
    fi
    grep -q 'claude_code' args.err
    echo "Invalid backend rejected as expected"
    test -x "$here/claude"
    env -i OUROBOROS_TELEMETRY=0 HOME="$run/home" PATH="$here:$python_mcp:/usr/bin:/bin" timeout 90 python "$here/check.py" 2>server.err
    env -i OUROBOROS_TELEMETRY=0 HOME="$run/home" PATH=/usr/bin:/bin "$root/$label-sdk/bin/python" "$here/sdk.py" "$label" 2>sdk.err
done
echo 'PASS both pins'
