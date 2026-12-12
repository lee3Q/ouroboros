# Played version vote conformance

A comparison may replace the incumbent only when both orders favor the earlier
app. This fixture exercises two successful plays. The model session, worker
edits, browser discovery and player are scripted by the completion-pass test
helpers. The prompt, final-message handling, parser, order reversal, selection,
snapshot and write-back run unchanged on temporary files. There is no live
provider, transport, browser, or judgment of visual quality.

The oracle in [test_restore_vote.py](test_restore_vote.py) separates the
one-number PICK_PROMPT contract and the two documented explicit forms from
robustness probes. A position is relative to its prompt. The first comparison
shows rounds 2 then 1. Only a vote of 2 requests the swapped comparison.
A swapped vote of 1 restores round 1. Otherwise round 2 survives.
The parser check includes any unused scripted answer, while the prompt count
checks short-circuiting independently.

## Reproduction

From the repository root with Python 3.12, run the current fixture with

```sh
uv run --frozen --python 3.12 --group mcp-test pytest -q tests/conformance/restore_vote
```

To compare both pinned revisions with the same fixture after that setup,
use a fresh directory for each revision. The first run intentionally fails.

```sh
runner="$PWD/.venv/bin/python"
suite=tests/conformance/restore_vote
for rev in 0a73acfb96435c7736d51ccd1001787252fc242d dc549d047477f801cdbf359dc88118159beb2342
do
    tree=$(mktemp -d)
    git archive "$rev" | tar -x -C "$tree"
    mkdir "$tree/$suite"
    cp "$suite/test_restore_vote.py" "$tree/$suite/"
    (cd "$tree" && PYTHONPATH="$tree/src:$tree" "$runner" -m pytest -q "$suite" --basetemp="$tree/results") || echo "Inspect $tree/results"
done
```

## Observations

| Check | Base | Candidate |
| --- | --- | --- |
| Documented comparisons passing | 7/7 | 7/7 |
| Boundary probes with an unexpected restoration | 8 | 0 |
| Other boundary failures limited to the parsed value | 2 | 0 |

The minimal pair starts with `2`. A second message of `1` restores the canvas
and deleted stylesheet on both revisions. A second message of `2` keeps
`<p>new</p>` without the stylesheet. Prepend a line containing only `"1"`
to that second message. The base finds the quoted number and restores both
files. The candidate abstains and keeps the newer page. In the reversed
quote and reversed nested object the base reads 2 instead of abstaining,
but keeps the correct files.

All 16 boundary probes are separate from the supported comparisons.
YES/NO, JSON fields and final lines have no special authority. Repeated lines
within one message do not represent independent votes. This suite makes no
claim about duplicate delivery by a transport or data lost before parsing.
An already truncated message indistinguishable from a valid digit cannot
be diagnosed from its text alone.
