#!/bin/sh
# Run from the repository root after dependency installation and Git fetch.
set -eu
tmp=$(mktemp -d)
trap 'rm -rf "$tmp"' EXIT
for ref in 0a73acfb96435c7736d51ccd1001787252fc242d \
           ed3a2faff6d51f5f5b89d967fe5c9f385fca8636 \
           56031c30e54848989f0c82ffcad9a10101e189be
do
    git archive "$ref" src > "$tmp/source.tar"
    mkdir "$tmp/$ref"
    tar -xf "$tmp/source.tar" -C "$tmp/$ref"
    env -i .venv/bin/python -IB tests/fixtures/budget_retry/probe.py \
        "$(printf '%.8s' "$ref")" "$tmp/$ref/src"
done
