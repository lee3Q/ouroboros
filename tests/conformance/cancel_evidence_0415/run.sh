#!/usr/bin/env bash
set -eu -o pipefail
here=$(cd "$(dirname "$0")" && pwd)
cd "$(git -C "$here" rev-parse --show-toplevel)"
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
case "$*" in
    ""|main|3137|14|C4|C5) ;;
    *) exit 2 ;;
esac
run() {
    if [[ $# -eq 3 && $3 != "$1" ]]; then return; fi
    mkdir "$tmp/$1"
    git archive --format=tar "$2" src | tar -x -C "$tmp/$1"
    PYTHONPATH="$tmp/$1/src" python -B "$here/probe.py" "$1"
}
run main 0a73acfb96435c7736d51ccd1001787252fc242d "$@"
run 3137 53d0d865ae629c03159ceeb60f4e330ecdf5d8da "$@"
run 14 9ec305f666fe55d77c2c3064a0bbfa04c6a285fe "$@"
run C4 68532156e266737181a03db82983a8441f301273 "$@"
run C5 148dbe917632421db90ae5490e7405e79a5e80f6 "$@"
