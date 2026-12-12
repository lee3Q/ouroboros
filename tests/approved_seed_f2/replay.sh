#!/bin/bash
set -euo pipefail
lab=$PWD/tests/approved_seed_f2
tmp=$(mktemp -d)
echo "$tmp"
git archive 2a3b26be8447b1fbfd570efe8c658cd23a82680e experiments/p2-0410 | tar -xC "$tmp"
p2=$tmp/experiments/p2-0410
sed "s|lab=\$PWD|lab=$tmp|" "$p2/run.sh" > "$tmp/base.sh"
bash "$tmp/base.sh"
git archive c48a2a33a800411cba846ca7dff5e863af271023 experiments/d5 | tar -xC "$tmp"
mkdir "$tmp/d5"
for pair in 3143:d388b3cb006d3d14cb68dc3f94624c83d4440607 3135:25701b9b87c4fd6861183200e7234258d6cb7525; do
    n=${pair%:*}
    mkdir "$tmp/d5/$n"
    git archive "${pair#*:}" src | tar -xC "$tmp/d5/$n"
    PYTHONPATH="$tmp/d5/$n/src" python "$tmp/experiments/d5/check.py" "$n" "$tmp/d5"
done
diff -u "$tmp/experiments/d5/report.md" "$tmp/d5/report.md"
mkdir "$tmp/out"
git show c48a2a33a800411cba846ca7dff5e863af271023:experiments/d5/fixture.json > "$tmp/out/fixture.json"
for pair in current:HEAD 3135:25701b9b87c4fd6861183200e7234258d6cb7525 5:356915ee36742628f016fb803d0bfe1c6ef3f779 19:43ce67772ae02ba38528c337de44aafb3aa8f236; do
    pin=${pair%:*}
    src=$PWD/src
    if [[ $pin != current ]]; then
        mkdir "$tmp/$pin"
        git archive "${pair#*:}" src | tar -xC "$tmp/$pin"
        src=$tmp/$pin/src
    fi
    (cd "$p2"; PYTHONPATH="$src" python "$lab/replay.py" "$pin" "$tmp/out") > "$tmp/$pin.log" 2>&1 || { tail -20 "$tmp/$pin.log"; exit 1; }
    tail -2 "$tmp/$pin.log"
done
