#!/usr/bin/env bash
set -euo pipefail
h=$(cd "$(dirname "$0")" && pwd)
py=$(realpath -s "$1")
t=$(bash "$h/prepare.sh")
echo "$t"
run() {
  local dir=$1 log=$2
  shift 2
  (cd "$dir"; "$py" "$h/guard.py" "$@") >"$t/$log" 2>&1 || { tail -25 "$t/$log"; exit 1; }
  grep -Fx 'CLI attempts 0' "$t/$log"
}
run "$t/full" units -m pytest -q -o addopts= tests/unit/execution/test_integration_contract_integrity.py tests/unit/mcp/tools/test_{completion_evaluation_gate,approval_manifest}.py tests/unit/auto/test_seed_yaml_roundtrip.py tests/unit/evaluation/test_mechanical_coverage_formats.py
tail -4 "$t/units"
run "$t/base" base.log "$h/pair.py"
run "$t/plus" plus.log "$h/pair.py"
run "$t/full" caplog "$h/cap.py"
grep "^CAP " "$t/caplog"
run "$t/full" newlog "$h/check.py"
run "$t" origlog "$h/originals.py"
"$py" "$h/verify.py" "$t"
