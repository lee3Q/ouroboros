# Retaining play diagnostics at the 20-note boundary

The last slice of play() could discard a real CDP timeout. In both input revisions
the receipt was saved, Save timed out and no final screenshot existed. With 19
unfocused typing warnings the timeout remained visible. With 20 or 21 it vanished.
A clean error list or the presence of a PNG cannot establish completion.

The runner extracts the unchanged R3 oracle and synthetic HTML from
`3079cc2911a51f1fe5c07441121a20add10a8419`. The two input revisions use the same
playtest.py blob, `be891ce9903e7acbedffd3dfd6bdee49ddea94db`.
The proposal mode applies R3's saved patch to the first input in a temporary
directory. The mixed case adds an absent control and slow drawing before Save.
The patch keeps the timeout but drops both the missing control and low FPS.

| Case | First input | Second input | Saved patch | Fixed |
| --- | --- | --- | --- | --- |
| R3 normal, omit, slow, missing, stop, timeout, edge (19) | 7/7 | 7/7 | — | 7/7 |
| R3 crowded (20) | fail | fail | — | pass |
| 21 distinct unfocused inputs | fail | fail | pass | pass |
| 21 plus missed click, slow frames and timeout | fail | fail | fail | pass |

## Reproduce

Run from the repository root with the three Git objects available, Python 3.12,
Pillow, tar, patch and an installed headless Chromium. Use an isolated runner
with outbound traffic blocked and loopback allowed. Set BROWSER to the absolute
path of a local Chromium launcher. Use a disposable profile and a sandbox where
available. The measured run used Chromium 156 with a synthetic-only launcher,
disabled sandbox, external host resolution blocked and socket filtering.
Do not point this runner at other content.

```sh
a=838499436fbe28701b26a81a8b3d16e1efc84f55
b=77ae0d202d45694c72f554c21a65f684f42b94c6
d=tests/conformance/play_0428
# Quick control and reproducer. The first command should fail on crowded.
"$d/check.sh" "$a" --browser "$BROWSER" normal edge crowded
"$d/check.sh" HEAD --browser "$BROWSER" normal edge crowded
# Run each command independently. Old failures return nonzero.
for rev in "$a" "$b" HEAD; do
    "$d/check.sh" "$rev" --browser "$BROWSER"
done
for rev in "$a" "$b" proposal HEAD; do
    "$d/check.sh" "$rev" extra --browser "$BROWSER"
    "$d/check.sh" "$rev" extra --mixed --browser "$BROWSER"
done
python -m pytest -q tests/unit/orchestrator/test_play_termination_0428.py
```

JSON replaces model output. The browser cases run parse_play_script and play
with real loopback HTTP, CDP, frame samples and PNG decoding. R3 shortens the
call deadline to 1.8 seconds for a 3.2-second busy handler. A timing-sensitive
frame check needs a healthy empty-page baseline. The separate unit test uses
a fake CDP pipe for stop, budget expiry, insertText timeout, ordinary completion
and an unexpected exception. No downstream verdict is asserted.

The fix retains the original ordering of surviving notes. One example of each
missed input kind, the terminal reason if any and bounded frame diagnostics
are reserved. Earlier ordinary notes fill the remaining slots. Repeated warnings
and individual details can still be omitted.

observations.jsonl records the measured browser cases. For R3, notes are
deduplicated for display and count includes repetitions. For the extra cases,
focus counts unfocused typing warnings and other contains the remaining notes.
The fixed source is `c6e25cf86e7fdb2839d02c8dd58bf51be95279a0`.

Separately, the adjacent pytest live suite hit a launch issue with two-digit
pipe descriptors under dash. Using Bash for descriptor wiring in the test
harness passed all 11 live cases. The R3 and extra runs above used the original
product pipe wiring. This change leaves the shell compatibility issue open.
