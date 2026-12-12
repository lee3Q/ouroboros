# Replaying the Claude usage contract

The public inputs in `test_claude_query_accounting.py` are synthetic wire dictionaries.
Only `claude_agent_sdk.query` is substituted in this suite. SDK 0.2.176 parses
the frames. The real ClaudeCodeAdapter.complete builds options, issues each
attempt, handles errors and JSON retries, and returns raw_response or
ProviderError.details. No product helper computes expected totals.

## Evidence

| Product source | Same 17 cases |
| --- | --- |
| Parent main `0a73acfb96435c7736d51ccd1001787252fc242d` | 14 failed, 3 passed |
| Provider change `ed3a2faff6d51f5f5b89d967fe5c9f385fca8636` | 17 passed |
| This tests-only branch | Identical product source, 210 passed with selected neighbors, 46 deselected |

The parent lost terminal metadata. For example, the cache TTL case returned
unknown tokens and cost where the terminal supplied 100 input, 20 output,
30 cache read, 40 cache creation and 0.125 USD. The provider change returns
190 tokens and 0.125 USD. The 11 and 29 TTL components already make up the 40.
The parent also lost the same report on a rejected tool-use partial.
Three controls pass on both revisions: assistant-only failure, second attempt
exit before a terminal, and a second error terminal missing both reports.

SDK sources in the installed package:

- `types.py` defines AssistantMessage, ResultMessage, ModelUsage and
  ConversationResetMessage. The latter documents running totals across turns.
  `_internal/message_parser.py` maps wire modelUsage to model_usage.
  The breakdown has no independent authority under this contract.
- `_internal/query.py` tracks turn completion separately from run completion
  and can raise ResultError after yielding the error frame. A repeated snapshot
  is a robustness probe, without a claim about its frequency.
- Each attempt here uses a fresh string query without resume. Within one query
  190 then 380 then a replay of 380 yields 380. Separate attempts with
  190 and 380 yield 570 and 0.5 USD. Distinct calls without a UUID retain
  their own reports. Missing terminal cost or usage withholds that aggregate
  independently. Missing keys and null metadata both denote unknown.
- A usable max-turn partial returns length on clean stream closure. With a
  trailing ResultError it currently returns an error carrying the same spend.
  Only spend preservation is asserted for the latter.
- Read-only cross-check at `56031c30e54848989f0c82ffcad9a10101e189be`:
  interview_usage.py consumes one returned metadata aggregate per completion.
  No persistence, streaming reset, real CLI, network or pricing behavior tested.

## Local replay

Use Linux with libseccomp, Python 3.12 and uv. Fetch dependencies first.
The wrapper isolates HOME, shadows both agent CLIs, blocks exec and network
connection/send syscalls, and probes the filter before pytest. The audit log
recorded only a denied Git probe. Adjacent tests have their own doubles.

```bash
uv sync --frozen --group claude-sdk-test --no-install-project
run=tests/unit/providers/replay_claude_usage.sh
bash "$run"
bash "$run" src -s -k partial_followed
bash "$run" src tests/unit/providers/test_claude_{sdk_types_contract,cli_output,code_adapter}.py \
  -k 'not fallback and not via_cli and not cli_transport and not subprocess'
before=$(mktemp -d)
git archive 0a73acfb96435c7736d51ccd1001787252fc242d src | tar -x -C "$before"
bash "$run" "$before/src"  # expected to fail on the parent
```
