#!/bin/sh
# From the repository root. Use an installed Chromium and a clean staging directory.
set -eu
d=tests/conformance/play_0412
case "${1-}" in
    main|proposal) rev=0a73acfb96435c7736d51ccd1001787252fc242d ;;
    16) rev=838499436fbe28701b26a81a8b3d16e1efc84f55 ;;
    3138) rev=77ae0d202d45694c72f554c21a65f684f42b94c6 ;;
    *) echo "usage: $0 main|16|3138|proposal [run.py arguments]" >&2; exit 2 ;;
esac
stage=$(mktemp -d)
trap 'rm -rf "$stage"' EXIT
git archive "$rev" src/ouroboros/core/project_env.py \
    src/ouroboros/orchestrator/verify_shell.py src/ouroboros/orchestrator/playtest.py \
    > "$stage/modules.tar"
tar -xf "$stage/modules.tar" -C "$stage"
mkdir -p "$stage/$d"
cp "$d/run.py" "$d/fixture.html" "$stage/$d/"
if [ "$1" = proposal ]; then
    (cd "$stage" && patch -s -p1) < "$d/owner.patch"
fi
shift
python "$stage/$d/run.py" "$@"
