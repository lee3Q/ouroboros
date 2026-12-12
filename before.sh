set -eu
h=$(realpath "$(dirname "$0")")
py=$(realpath -s "$1")
t=$(mktemp -d)
for pair in m4:936990398e015fd8281d680f99a2d8465760e809 c8:3ccf7d49e8efaae17237269953981257e8862c05 r5b:1e857caf69cf6302fb9e7609757ba4bcf09b9e38; do
  x=$t/${pair%:*}
  mkdir "$x"
  git archive "${pair#*:}" src pyproject.toml | tar -xC "$x"
done
cp tests/conformance/default_choice_0507/flow.py "$t/r5b/"
(cd "$t/r5b"; "$py" "$h/guard.py" flow.py before)
for which in m4 c8 final; do
  x=$t/$which
  if [ "$which" = final ]; then x=$PWD; else
    git archive HEAD tests/{,unit/,unit/mcp/,unit/mcp/tools/,unit/evaluation/}__init__.py tests/unit/mcp/tools/test_approval_manifest.py tools/approval_yaml/contract.py tests/unit/evaluation/test_{mechanical,coverage_precision}.py | tar -xC "$x"
  fi
  tests=(tools/approval_yaml/contract.py)
  if [ "$which" != m4 ]; then
    if [ "$which" = c8 ]; then tests=(); fi
    for v in 100.0 99.999999999999999;do
      tests+=("tests/unit/evaluation/test_coverage_precision.py::test_single_percentage[$v-colon]")
    done
  fi
  echo "$which"
  rc=0
  (cd "$x"; "$py" "$h/guard.py" -m pytest -o addopts= -p no:cacheprovider -q --tb=line "${tests[@]}") || rc=$?
  if [ "$which" = final ];then test "$rc" = 0;else test "$rc" = 1;fi
done
