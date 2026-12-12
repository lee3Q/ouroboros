#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
work=$(mktemp -d "$PWD/run.XXXXXXXX")
cp pins pairs *.lock graph.py integrity.py compose.py run.py probe.py barrier.py guard.py cross.py extra.py extra.sh fetch.sh report.py "$work/"
cp matrix.txt "$work/"
cd "$work"
echo "$PWD"
export UV_CACHE_DIR="$PWD/cache" GIT_TERMINAL_PROMPT=0
git init -q --bare objects.git
bash fetch.sh
python3 graph.py
python3 compose.py
for profile in mcp claude; do
    uv venv --python 3.12 "$profile"
    uv pip install --python "$profile/bin/python" -r "$profile.lock"
done
python3 guard.py
python3 run.py >results.jsonl
bash extra.sh
python3 integrity.py
python3 report.py
