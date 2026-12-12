#!/usr/bin/env bash
set -euo pipefail
root=$PWD
py=$(realpath -s "${1:-.venv/bin/python}")
i3=7f11ae5cc8307a387a82c1eb2bcb4d7a3fad0f42
m4=936990398e015fd8281d680f99a2d8465760e809
tmp=$(mktemp -d)
echo "$tmp"
git archive "$i3" experiments/i3-0505 | tar -xC "$tmp"
h=$tmp/experiments/i3-0505
patch -s "$h/check.py" < tools/approval_yaml/stdio.patch
tree=$(bash "$h/prepare.sh")
echo "$tree"
run() {
    local dir=$1 label=$2
    shift 2
    (cd "$dir" && "$py" "$h/guard.py" "$@") > "$tmp/$label" 2>&1 ||
        { tail -30 "$tmp/$label"; exit 1; }
    grep -Fx 'CLI attempts 0' "$tmp/$label"
}
# M4 adds the non-text guard to the F2 baseline used by I3.
src=src/ouroboros/mcp/tools
git show "$m4:$src/session_seed_handler.py" > "$tree/full/$src/session_seed_handler.py"
cmp "$tree/full/$src/authoring_handlers.py" <(git show "$m4:$src/authoring_handlers.py")
run "$tree/full" before "$h/check.py" before
grep -E '^(WIRE|I3=)' "$tmp/before"
cmp <(sed -n 's/^I3=//p' "$tmp/before") tools/approval_yaml/before.jsonl
cp "$root/$src/authoring_handlers.py" "$tree/full/$src/"
run "$tree/full" after "$h/check.py" after
grep -E '^(WIRE|I3=)' "$tmp/after"
cmp <(sed -n 's/^I3=//p' "$tmp/after") tools/approval_yaml/after.jsonl
run "$tree/full" related -m pytest -q -o addopts= tests/unit/execution/test_integration_contract_integrity.py tests/unit/mcp/tools/test_completion_evaluation_gate.py tests/unit/auto/test_seed_yaml_roundtrip.py
tail -4 "$tmp/related"
run "$root" unit -m pytest -q -o addopts= tests/unit/mcp/tools/test_{approval_manifest,approved_seed_constraints,session_goal_type}.py tests/unit/bigbang/test_session_seed.py
tail -4 "$tmp/unit"
sed 's/\["x"\], 7, True/["x"], 7, 1.5, True/' tools/goal_boundary/probe.py > "$tmp/goal.py"
run "$root" goals "$tmp/goal.py"
grep -F '1.5 schema OK, direct None stdio None' "$tmp/goals"
run "$root" scalars tools/approval_yaml/scalars.py
tail -3 "$tmp/scalars"
# Exercise the identical independent oracle against pristine M4 and this checkout.
mkdir -p "$tmp/m4/tools/approval_yaml"
git archive "$m4" src tests pyproject.toml | tar -xC "$tmp/m4"
cp tools/approval_yaml/contract.py "$tmp/m4/tools/approval_yaml/"
if (cd "$tmp/m4" && "$py" "$h/guard.py" -m pytest -q -o addopts= tools/approval_yaml/contract.py) > "$tmp/contract" 2>&1; then
    echo "Expected the M4 NEL regression" >&2
    exit 1
fi
grep -F 'test_approved_yaml_fidelity[nel]' "$tmp/contract"
grep -F '1 failed, 8 passed' "$tmp/contract"
grep -Fx 'CLI attempts 0' "$tmp/contract"
run "$root" fixed -m pytest -q -o addopts= tools/approval_yaml/contract.py
tail -3 "$tmp/fixed"
