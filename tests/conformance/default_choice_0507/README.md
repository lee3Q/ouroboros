# Default MCP first-choice replay

## One-minute review

Compare the single factory import in fanout_composition.py with the two
registration paths in test_registration.py. The separate interview instance
constructed for Auto in server/adapter.py does not supply the registered tool.
Read the save, rejection and disk reload assertions in [flow.py](flow.py).

| Display and request | Parent default | Updated default |
| --- | --- | --- |
| Name, Email, City changes to Name, City, Email via save_state | Old 2 saves City | Missing or old revision asks again |
| Same edit, multiple selections | Old [2,1] saves City, Name | Pending bytes stay unchanged |
| Redisplay and explicitly select 3 or [3,1] | | Email or Email, Name with indices [3,1] |

The probe launches a real server subprocess through MCP Client with
StdioServerParameters. Server construction, registry, schema, stdio, provider
adapter, interview engine, state changes and reloads run in product code.
The Claude SDK options, query and result are synthetic. Each case uses a fresh
home. The log records one query for display and one for the accepted answer.
Rejections must leave the query count and pending snapshot unchanged.

The optional string first_question_revision is required for positional
arguments. Keep it with the exact presentation from result metadata. On a
rejection resume by session ID and ask again. Never attach a new revision to
an old position. A literal answer of "2" remains text. The handler computes
the digest after load or successful save and compares against a fresh load
before mapping positions. It covers session ID, ordered display, question
identity and revisions. It cannot authenticate a viewer or detect a byte-for-byte
snapshot restoration. The existing file CAS covers cooperating saves.
The R5b tests exercise competing commits and cancellation at the handler
layer. Direct base-handler construction, Auto internals, plugin dispatch,
custom fake engines and plain legacy placeholder policy are outside this probe.

## Reproduce on Linux with libseccomp and Python 3.12

Run from the checkout root. Install dependencies before the offline launcher.
The launcher restricts socket creation and connection, traps provider commands
on PATH and propagates restrictions to subprocesses.

```sh
uv sync --python 3.12 --frozen --group mcp-test --no-install-project
uv pip install pexpect==4.9.0
root=$PWD
d=tests/conformance/default_choice_0507
b=tests/conformance/choice_revision_0445
offline() { "$root/.venv/bin/python" "$root/$b/offline.py" "$@"; }
base=$(mktemp -d)
git archive 1e857caf69cf6302fb9e7609757ba4bcf09b9e38 src | tar -x -C "$base"
(cd "$base" && offline "$root/$d/flow.py" before before_multi)
offline "$d/flow.py"
offline -m pytest -q "$d" "$b" tests/unit/mcp/tools/test_structured_first_question.py tests/unit/mcp/tools/test_first_multi_selection.py tests/unit/mcp/test_fanout_composition_wiring.py tests/unit/mcp/server/test_interview_prompt_mode_wiring.py
```

For the separate 69-row PTY control follow [Original PTY comparison](../choice_revision_0445/README.md#original-pty-comparison).
It uses archived historical sources and a synthetic provider adapter. Its
expected safety failures describe those sources only.
