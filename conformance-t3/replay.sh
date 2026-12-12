#!/bin/bash
set -euo pipefail
root=$PWD
py=$root/.venv/bin/python
guard=$root/conformance-t3/offline.py
t1=9c7efd2bd1c62a94bcd92d092f73c9b6f570b2d2
t2=2335f0bc0eb1867f4cfa7c5a363e4732fb09a88c
d=$(mktemp -d)
trap 'rm -rf "$d"' EXIT
git archive "$t1" src | tar -xC "$d"
git archive "$t2" conformance-t2 | tar -xC "$d"
"$py" "$guard" conformance-t3/delta.py >"$d/current.jsonl"
cd "$d"
"$py" "$guard" "$root/conformance-t3/delta.py" --int-only >baseline.jsonl
cmp baseline.jsonl current.jsonl
echo "Explicit integer and default controls match T1"
p=conformance-t2
"$py" "$guard" "$p/probe.py" >before
cmp "$p/matrix.tsv" before
rc=0
"$py" "$p/hud_parity.py" <before || rc=$?
test "$rc" = 1
# Only change the two HUD expectations after the original type/schema checks.
sed -i '/^    assert n == "ac_tree_hud" and not error$/a\    integer = True' "$p/probe.py"
mkdir fixed
ln -s "$root/src" fixed/src
mv "$p" fixed/
cd fixed
"$py" "$guard" "$p/probe.py" >after
"$py" "$p/hud_parity.py" <after
"$py" - <<'PY'
from pathlib import Path
before, after = [Path(p).read_bytes().splitlines(keepends=True) for p in ("../before","after")]
assert len(before) == len(after) == 398
expected = {
    ("cursor","1.0"): "cursor-1/nodes-3",
    ("cursor","2.0"): "cursor-2/nodes-0",
    ("max_nodes","2.0"): "cursor-0/nodes-2",
    **{("max_nodes", v): "cursor-0/nodes-1" for v in ("1.0","0.0","-1.0")},
}
for old, new in zip(before, after):
    if old == new:
        continue
    tool, field, value, schema, handler, outcome = new.decode().rstrip("\n").split("\t")
    assert tool == "ouroboros_ac_tree_hud" and schema == handler == "1"
    assert outcome == expected.pop((field,value))
    assert old.replace(b"cursor-0/nodes-3", outcome.encode()) == new
    print(field,value,outcome)
assert not expected
print("397 rows: 391 identical, 6 expected HUD changes")
PY
