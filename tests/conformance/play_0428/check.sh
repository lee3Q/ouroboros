#!/bin/sh
# From the repository root, with R3 and the target revision fetched.
set -eu
rev=${1:?target commit or proposal}
shift
r3=3079cc2911a51f1fe5c07441121a20add10a8419
d=tests/conformance/play_0412
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
git archive "$r3" "$d" > "$stage/oracle.tar"
tar -xf "$stage/oracle.tar" -C "$stage"
target=$rev
if [ "$rev" = proposal ]; then target=838499436fbe28701b26a81a8b3d16e1efc84f55; fi
git archive "$target" src/ouroboros/core/project_env.py \
    src/ouroboros/orchestrator/verify_shell.py src/ouroboros/orchestrator/playtest.py > "$stage/src.tar"
tar -xf "$stage/src.tar" -C "$stage"
if [ "$rev" = proposal ]; then
    (cd "$stage" && patch -s -p1 < "$d/owner.patch")
fi
if [ "${1-}" = extra ]; then
    shift
    cp tests/conformance/play_0428/extra.py "$stage/$d/"
    execfile=extra.py
else
    execfile=run.py
fi
python "$stage/$d/$execfile" "$@"
