#!/usr/bin/env bash
set -euo pipefail
d=$(dirname "$0")
tmp=$(mktemp -d)
git archive 0a73acfb96435c7736d51ccd1001787252fc242d src | tar -x -C "$tmp"
git archive 88b334fc8c1e5346e89c01685e735c246d3845a1 src | tar -x -C "$tmp" --transform='s,^src,n1,'
export PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
function observe {
  local src="$tmp/src"
  if [[ $1 == n1 ]]; then src="$tmp/n1"; fi
  PYTHONPATH="$src" .venv/bin/python "$d/bench.py" "$@" | sed -n 's/^RESULT //p'
}
for kind in whole current mixed; do
  for v in parent n1; do observe "$v" 3 "$kind" 1; done
done
for n in 1000 10000 100000; do
  for v in parent n1 n1 parent parent n1; do
    observe "$v" "$n" mixed "$(( n==1000 ? 201 : 2001 ))"
  done
done
for v in parent n1 n1 parent parent n1; do
  observe "$v" 10000 current 64
done
