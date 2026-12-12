set -eu
h=$(realpath "$(dirname "$0")")
x=$1
mkdir -p "$x"
i3=$(awk '$1=="I3"{print $2}' "$h/pins")
for f in check.py fixture.json; do git show "$i3:experiments/i3-0505/$f" >"$x/$f"; done
patch -F0 "$x/check.py" <tools/approval_yaml/stdio.patch
patch -F0 "$x/check.py" <"$h/cross.patch"
cp tests/conformance/default_choice_0507/flow.py "$x/"
patch -F0 "$x/flow.py" <"$h/choice.patch"
cp tests/conformance/process_streams_0510/{probe,child}.py "$x/"
patch -F0 "$x/probe.py" <"$h/r7.patch"
