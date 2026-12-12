# Positional answers across interview resume

## One-minute review

Read [fixture.json](fixture.json) and [the pre-run rules](PLAN.md).
In [observed.jsonl](observed.jsonl), compare the rows ending in
`legacy/multi/pending`, `legacy/multi/revision` and `legacy/multi/renew`.
Look at the first history entry, then the accepted flag and the MCP calls.
Run `python conformance/r5_legacy_0413/check.py` to list safety violations and
compare both targets offline. A successful check means the evidence agrees,
including failures.

## Reproduce

From the repository root on this branch, use Linux, Git, tar, uv and Python 3.12.
Fetch the two immutable objects if absent. Both pull requests had the same
main base as upstream and the fork. The runner verifies both merge bases.
It exports #18 to a temporary directory, then applies the #10 source diff
there for the combination. It never checks out either contributor branch.

```sh
git fetch --no-tags origin 0a73acfb96435c7736d51ccd1001787252fc242d \
  f500d67de966310c74ebfd2d4a5e66f2b9ccc316 \
  824f318b7d168cb1f1618e77478175b4d743b467
uv sync --python 3.12 --frozen --no-dev --no-install-project --extra mcp
uv pip install pexpect==4.9.0
d=conformance/r5_legacy_0413
.venv/bin/python "$d/replay.py" legacy/multi/revision legacy/multi/renew
.venv/bin/python "$d/replay.py" > /tmp/interview-replay.jsonl
.venv/bin/python "$d/check.py" /tmp/interview-replay.jsonl
```

Replay exits 1 on safety violations. A traceback or incomplete output indicates
a harness error. Filters match substrings in target/format/mode/case IDs.
Set TRACE=1 for local terminal output. Keep raw logs local as they include paths.

## Execution boundaries

Each case starts in a fresh temporary home with a real InterviewEngine save.
The fixture builds the first round explicitly. Missing fields, option edits and
truncation are deliberate file inputs. The real Typer app runs in a subprocess
on a PTY with init start --resume and a dedicated state directory. The selected
provider factory returns a deterministic adapter. MCP calls invoke the real
InterviewHandler directly with that adapter. No wire server, external model,
mock prompts, mock state store or replacement interview loop. Q denotes one
question completion and S one ambiguity completion. An empty string means no
provider calls. The CLI stops before Seed. The first-Seed event in #10 excludes
resume. No effort total is inferred on either path.

The bytes pair contains SHA-256 prefixes before and after CLI. Assertions use
full byte equality for refusal. Submission and final cover the MCP write.
Digest values vary with revisions and timestamps. Delta lists changed top-level
fields. History gives question, response and multi indices in order. The runner
also compares the normalized first round with all its metadata, and reloads
through the engine. The same case seeds selection-shaped text without indices.
A single selection and the same typed answer can have identical saved form.
The unbound row is a repeated sparse multi control. Counts include these
controls and do not represent independent defect counts.

The primary plan was committed in ae6f4bec44c8112259972744d20b3796ecae9283.
The revision and renewed selection controls were specified separately in
e52b152b2b03e73c977a7992329201887eafb581 after observing stale positions.

## Findings

| Input | Before and after | Interpretation |
| --- | --- | --- |
| Base, pending single | CLI asks two questions, records Email against Which channel?, exits 0 on interrupt. The old presentation remains bound to another question and reload fails. | Reproduced base defect. |
| Structured pending on either target | Exit 1 with MCP guidance, identical bytes, no CLI call. Fresh MCP submission saves Email or ordered Email and Name, then asks Which channel? once. | The guard prevents the base corruption. |
| Answered, finish or cancel | Two question calls. Only finish adds one scoring call. Cancel retains Q2 and leaves Q3 unanswered outside the saved history. Finish retains both Email replies and marks completed. | No deduplication or loss of confirmed answers observed. |
| Truncated JSON or changed confirmed multi with indices | Load error, no calls, identical bytes. Changed single retains Email as text. | Unsupported damaged input is rejected. A single answer has no stored index to cross-check. |
| Pending, positions swapped after display | Old 2 becomes City. Old [2,1] becomes City and Name. MCP accepts, writes and calls once. Engine revision advancement reproduces this. | Positional consent fails the fixed safety rule. |
| Redisplay after the swap | New 3 or [3,1] restores Email or Email and Name. | A person must confirm the new list. A matching string alone cannot establish intent. |
| Plain legacy pending without presentation | Which columns to export? disappears. Which channel? receives Email. Reload succeeds. | Real question replacement outside the structured guard. No confirmed response was lost. |

In src/ouroboros/cli/commands/init.py the resume guard needs a pending
presentation. In bigbang/interview_answer_recording.py a question-only round
can be refreshed as a placeholder. Distinguishing intentional placeholders
from questions already displayed is a product decision. The plain fixture
cannot prove which kind was originally shown.

In mcp/tools/authoring_handlers.py selection uses the pending presentation
loaded for this request. The positional request carries no binding to the
previous display. A newer save before submission is different from a write
conflict during submission. This demonstrates a conditional misbinding at
that interface. The fixture supplies the intervening edit. It does not show
that ordinary CLI resume spontaneously reorders options. Treat a changed
presentation as requiring fresh confirmation. No new failure unique to the
combination appeared.

The capture has 69 rows. Each target contributes 27 passing and seven
violating rows (four stale, two revision, one plain). The base negative
control is the fifteenth violating row. The comparison ignores volatile
digests but retains their equality relationships. The baseline and two
target batches were run separately with at most two processes driving
cases concurrently. The default command runs serially.
