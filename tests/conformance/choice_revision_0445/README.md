# Confirming a position in a structured first question

This opt-in experiment uses the existing interview tool name. Register
`ChoiceRevisionHandler` from `ouroboros.mcp.tools.choice_revision_handler`
in place of `InterviewHandler` in an isolated MCP server. The default factory,
CLI and storage implementation are unchanged. The default handler still
accepts unbound positions. The SDK registration example is in
[test_sdk](test_choices.py).

## One-minute review

Read the selection and state file assertions in [probe.py](probe.py).
The question is “Which columns to export?” The first display lists Name,
Email, City. A second process swaps Email and City through the save API.
The third reads the original selection JSON and submits it. Each run starts
in a fresh directory and reloads the resulting interview from disk.

| Request | Existing handler | Opt-in handler |
| --- | --- | --- |
| Old 2 | City | Rejected, pending file unchanged |
| Old [2, 1] | City, Name | Rejected, pending file unchanged |
| Redisplay, confirm 3 | — | Email |
| Redisplay, confirm [3, 1] | — | Email, Name, indices [3, 1] |

The two stale submissions made zero completion calls with the opt-in handler.
Each newly confirmed answer made one. See `test_edit_at_commit` for the two
orderings of the same competing save. The barrier wraps the real snapshot
writer. An edit winning first prevents an answer or follow-up. An answer
winning first preserves Email and the old editor receives a conflict.

## Client contract

Keep the returned `meta.first_question_revision` alongside the exact
`meta.first_question_presentation` shown. Echo the revision with
`selected_first_choice`, `selected_first_choices` (including []), or
`selected_first_choices_text` (including "-"). When missing or stale, resume
with session_id, show the current list, and collect a new selection. Never
attach a fresh revision to an old answer. After a save error check persisted
state first. A typed `answer` such as "2" stays literal.

The digest covers the session, question identity, ordered presentation,
requirement input version and persistence revision. It is a consistency
check, not proof that a human saw a screen. Clients must retain the issued
pair. There are no stable option IDs to recover the original intent of
a bare position. Older saved questions with a stable timestamp can be
redisplayed even without a persistence revision. Missing identity fields
that change on load may prevent confirmation. Tokenless legacy intent
remains unverified. Plain placeholders without presentation remain a
separate policy question.

Changing only updated_at at a fixed version has no effect. Every API save
rotates the storage revision, including metadata-only saves and a saved
edit followed by undo. These require confirmation. An abandoned unsaved
edit has no effect. A cancelled save may already have committed. The
existing file CAS protects cooperating writers. An out-of-band rewrite
that keeps the same revision after validation can evade that CAS. Restoring
the identical unversioned snapshot also leaves no observable history.

## Reproduction

Use Linux with libseccomp, Python 3.12 and uv from the checkout root.
Install dependencies before running any probes. The offline launcher
uses a private home and executable directory, CLI traps and inherited
denials for socket, connect and io_uring_setup. Local socket pairs support
asyncio. The subprocess probe uses the real in-process handler and disk
engine in each worker. Only completion transport is synthetic. The SDK
test uses the in-memory client with stdio startup suppressed.

```sh
uv sync --python 3.12 --frozen --group mcp-test --no-install-project
uv pip install pexpect==4.9.0
d=tests/conformance/choice_revision_0445
offline() { .venv/bin/python "$d/offline.py" "$@"; }
offline "$d/probe.py" --before
offline "$d/probe.py"
offline -m pytest -q "$d" tests/unit/mcp/tools/test_structured_first_question.py tests/unit/mcp/tools/test_first_multi_selection.py
```

The old and new probes both exit zero when their respective observations
match. The targeted suite passed 21 new and 47 existing tests.

## Original PTY comparison

The original matrix runs immutable sources, separately from the opt-in
experiment. Its comparator matched all 69 published observations. All 24
structured pending CLI refusals preserved the bytes with no provider call.
The 15 safety violations comprise 8 stale file edits, 4 edits via the save API,
2 plain replacements and 1 base control. The 12 stale submissions accepted
City at the MCP boundary after the CLI had preserved the file.

```sh
r=70296ec1ee1f925049e90b7fd0039eb97b69886c
git fetch --no-tags --no-write-fetch-head origin "$r" 0a73acfb96435c7736d51ccd1001787252fc242d f500d67de966310c74ebfd2d4a5e66f2b9ccc316 824f318b7d168cb1f1618e77478175b4d743b467
tmp=$(mktemp -d)
git clone --shared --no-checkout . "$tmp/replay"
git archive "$r" conformance/r5_legacy_0413 | tar -x -C "$tmp/replay"
p="$tmp/replay/conformance/r5_legacy_0413"
offline "$p/replay.py" > "$tmp/rows" || test "$?" = 1
offline "$p/check.py" "$tmp/rows"
```

The original replay intentionally exits 1 for safety violations. A successful
comparison confirms the failure pattern. The original runner uses a real
CLI on a PTY and a deterministic provider adapter.
