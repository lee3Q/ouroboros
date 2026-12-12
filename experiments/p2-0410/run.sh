#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
lab=$PWD/experiments/p2-0410
tmp=$(mktemp -d)
export HOME=$tmp PYTHONDONTWRITEBYTECODE=1 PYTHONHASHSEED=0
mkdir "$tmp/out"
git show c48a2a33a800411cba846ca7dff5e863af271023:experiments/d5/check.py > "$tmp/check.py"
echo "0438b226aab7ce4959a23e945788e0af716978e50ad12500c03a8be284539ff3  $tmp/check.py" | sha256sum -c -
for pair in 3143:d388b3cb006d3d14cb68dc3f94624c83d4440607 3135:25701b9b87c4fd6861183200e7234258d6cb7525 5:356915ee36742628f016fb803d0bfe1c6ef3f779 19:43ce67772ae02ba38528c337de44aafb3aa8f236; do
    pin=${pair%:*}
    mkdir "$tmp/$pin"
    git archive "${pair#*:}" src | tar -x -C "$tmp/$pin"
    (cd "$lab"; PYTHONPATH="$tmp/$pin/src" python flow.py "$pin" "$tmp/out") > "$tmp/$pin.log" 2>&1 || { tail -25 "$tmp/$pin.log"; exit 1; }
done
echo "$tmp/out"
(cd "$lab"; python score.py "$tmp/out")
diff -ru "$lab/evidence" "$tmp/out"
