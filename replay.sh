# Run from a new EMPTY scratch Git repository with the pinned objects available.
set -euo pipefail
h=$(realpath "$(dirname "$0")")
test -z "$(git status --porcelain)"
if git rev-parse --verify HEAD >/dev/null 2>&1; then exit 2; fi
t=$(mktemp -d)
echo "Private logs $t"
bash "$h/build.sh" >"$t/trees"
cmp "$h/trees" "$t/trees"
test "$(git rev-parse HEAD^{tree})" = ea14db11e297e8eb181ef5a6fc01e94be7a58c64
export UV_CACHE_DIR="$t/cache"
UV_PROJECT_ENVIRONMENT="$t/mcp" uv sync --python 3.12 --frozen --no-install-project --extra mcp
UV_PROJECT_ENVIRONMENT="$t/claude" uv sync --python 3.13 --frozen --no-install-project --extra claude
mv "$t"/claude/lib/python3.13/site-packages/claude_agent_sdk/_bundled/claude "$t/disabled-sdk"
m=$t/mcp/bin/python
c=$t/claude/bin/python
bash "$h/prepare.sh" "$t/probes"
for py in "$m" "$c"; do "$py" "$h/guard.py" -c pass; done
bash "$h/before.sh" "$m" >"$t/before" 2>&1
"$m" "$h/guard.py" "$t/probes/flow.py" normal swap swap_multi >"$t/choice" 2>&1
"$c" "$h/guard.py" "$h/bridge.py" "$m" >"$t/bridge" 2>&1
"$c" "$h/guard.py" -I "$t/probes/probe.py" >"$t/streams" 2>&1
"$m" "$h/guard.py" "$t/probes/check.py" after >"$t/cross" 2>&1
python3 "$h/verify.py" "$t/cross" >"$t/observed"
cmp "$h/results.tsv" "$t/observed"
"$m" "$h/guard.py" -m pytest -q -o addopts= -p no:cacheprovider --tb=short \
 tests/integration/mcp/test_{project_status_limit,sdk_schema_errors}.py \
 tests/conformance/{choice_revision_0445/test_choices,default_choice_0507/test_registration}.py \
 tests/unit/providers/test_codex_cli_adapter.py tests/unit/mcp/tools/test_run_evaluate_chaining.py >"$t/adjacent" 2>&1
for py in "$m" "$c"; do
  label=$(basename "$(dirname "$(dirname "$py")")")
  rc=0
  "$py" "$h/guard.py" -m pytest -o addopts= -q --tb=short -p no:cacheprovider \
    $(cat "$h/units") tests/integration/test_checkpoint_plan.py >"$t/$label.unit" 2>&1 || rc=$?
  echo "$label raw exit $rc"
  tail -4 "$t/$label.unit"
  "$py" "$h/guard.py" "$h/control.py" >"$t/$label.control" 2>&1
  tail -3 "$t/$label.control"
done
git diff --exit-code HEAD
