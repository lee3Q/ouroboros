set -euo pipefail
tree=$(python3 -c 'import json;print(json.load(open("trees.json"))["full"]["tree"])')
git --git-dir=objects.git archive "$tree" tests/{,unit/,unit/orchestrator/}__init__.py tests/unit/orchestrator/test_completion_pass.py tests/integration/mcp/test_sdk_schema_errors.py tests/unit/{providers/test_claude_sdk_types_contract,bigbang/test_interview_usage_ledger,auto/test_seed_yaml_roundtrip,orchestrator/test_auto_reapproval}.py | tar -x -C trees/full
python3 cross.py >cross.out 2>cross.err
python3 extra.py >extra.out 2>extra.err
