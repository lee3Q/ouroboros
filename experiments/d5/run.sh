#!/usr/bin/env bash
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
lab=$PWD/experiments/d5
tmp=$(mktemp -d)
export UV_CACHE_DIR=$tmp/cache UV_PROJECT_ENVIRONMENT=$tmp/env
export PYTHONDONTWRITEBYTECODE=1
HOME=$tmp uv sync --python 3.12 --frozen --no-dev --no-install-project
git init -q "$tmp/pr"
git -C "$tmp/pr" fetch -q --depth=1 https://github.com/Q00/ouroboros.git \
    refs/pull/3135/head:refs/heads/p3135 refs/pull/3143/head:refs/heads/p3143
for pair in 3143:d388b3cb006d3d14cb68dc3f94624c83d4440607 3135:25701b9b87c4fd6861183200e7234258d6cb7525; do
    n=${pair%:*}
    sha=${pair#*:}
    test "$(git -C "$tmp/pr" rev-parse "p$n")" = "$sha"
    mkdir "$tmp/$n"
    git -C "$tmp/pr" archive "$sha" src | tar -x -C "$tmp/$n"
    HOME="$tmp" PYTHONPATH="$tmp/$n/src" "$tmp/env/bin/python" "$lab/check.py" "$n" "$tmp"
done
echo "PASS $tmp/report.md"
if test -f "$lab/report.md"; then diff -u "$lab/report.md" "$tmp/report.md"; fi
