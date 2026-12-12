#!/usr/bin/env bash
set -euo pipefail
d=research/sqlite-cursor-0515
w=$(mktemp -d)
trap 'rm -rf "$w"' EXIT
git archive 1aab5dc8a5dbadbe9b5be8a42fc72f9094d9dfce src | tar -xC "$w"
git show 364da661cb4788411b506f53520d8710bbc64595:research/sqlite-queryplan-0505/bench.py > "$w/n2.py"
export OUROBOROS_TELEMETRY=0 OUROBOROS_DASHBOARD=0
run() {
    local source=src
    if [[ $1 == before ]]; then source=$w/src; fi
    PYTHONPATH="$w:$source" "${PYTHON:-.venv/bin/python}" -B "$d/measure.py" "$@"
}
if [[ ${1:-} == controls ]]; then
    mkdir "$w/parent"
    git archive 0a73acfb96435c7736d51ccd1001787252fc242d src | tar -xC "$w/parent"
    for kind in mixed current; do
        for rev in parent before after; do
            source=src
            if [[ $rev == parent ]]; then source=$w/parent/src; fi
            if [[ $rev == before ]]; then source=$w/src; fi
            PYTHONPATH="$source" "${PYTHON:-.venv/bin/python}" -B "$w/n2.py" "$rev" 3 "$kind" 1
        done
    done
    exit
fi
if [[ ${1:-} == tests ]]; then
    shift
    run after tests "$@"
    exit
fi
for shape in '1000 mixed 201' '10000 current 64' '10000 mixed 2001' '100000 mixed 2001' '1000 sparse 64' '10000 upgrade 64' '10000 fresh 64'; do
    read -r n kind page <<< "$shape"
    for rev in before after after before before after; do
        run "$rev" "$n" "$kind" "$page"
    done
done
