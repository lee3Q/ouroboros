#!/usr/bin/env bash
set -euo pipefail
h=$(cd "$(dirname "$0")" && pwd)
mapfile -t pins < "$h/pins"
for p in "${pins[@]}"; do test "$(git rev-parse "$p^{commit}")" = "$p"; done
read -r base f1 f2 five nineteen u1 c7 c8 p1 p2 d5 old author <<< "${pins[*]}"
for pair in "$five $nineteen" "$nineteen $u1" "$nineteen $c7" "$old $f1" "$author $f2"; do
  git merge-base --is-ancestor $pair
done
t=$(mktemp -d)
echo "$t"
for pair in "3143 $author" "3135 $old" "5 $five" "base $f2"; do
  read -r label sha <<< "$pair"
  git clone -qs --no-checkout . "$t/$label"
  git -C "$t/$label" checkout -q --detach "$sha"
done
git archive "$p1" conformance/p1 | tar -xC "$t"
git archive "$p2" experiments/p2-0410 | tar -xC "$t"
git show "$d5:experiments/d5/fixture.json" > "$t/fixture.json"
for x in plus full; do
  mkdir "$t/$x"
  git archive "$f2" src tests pyproject.toml | tar -xC "$t/$x"
  if [[ $x == plus ]]; then heads=("$five"); else heads=("$c7" "$u1" "$c8" "$f1"); fi
  for head in "${heads[@]}"; do
    ancestor=$(git merge-base "$base" "$head")
    [[ $head != "$u1" ]] || ancestor=$nineteen
    git diff --binary "$ancestor" "$head" -- src | (cd "$t/$x"; git apply --whitespace=nowarn)
    while read -r file; do
      cmp "$t/$x/$file" <(git show "$head:$file")
    done < <(git diff --name-only "$ancestor" "$head" -- src)
  done
done
git archive "$f1" tests/unit/execution/test_integration_contract_integrity.py tests/unit/orchestrator/test_coordinator.py | tar -xC "$t/full"
git archive "$c7" tests/unit/mcp/tools/test_{run_evaluate_chaining,completion_evaluation_gate}.py | tar -xC "$t/full"
git archive "$u1" tests/unit/auto/test_seed_yaml_roundtrip.py | tar -xC "$t/full"
git archive "$c8" tests/unit/evaluation/test_mechanical{,_coverage_formats}.py | tar -xC "$t/full"
