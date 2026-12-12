#!/usr/bin/env bash
# Run from the branch root with three detached checkouts in one directory.
set -eu
base=$(cd "$1" && pwd)
root=$(git rev-parse --show-toplevel)
out=$(mktemp -d)
echo "Evidence in $out"
cd "$out"
"$root/.venv/bin/python" -B "$root/conformance/p1/probe.py" "$base" "${@:2}"
