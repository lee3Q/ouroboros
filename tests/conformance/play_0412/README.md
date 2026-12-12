# Browser play conformance

A timeout can disappear from a partial PlayReport. With 19 unfocused typing
warnings, the Save timeout occupies note 20. With 20 warnings the same real
CDP timeout is dropped by the final slice in play(). Both runs save only the
receipt. A consumer cannot infer success from no errors or from screenshot
presence. The runner does not expose a positive completion flag.

| Source | Pinned commit |
| --- | --- |
| main (both repositories) | 0a73acfb96435c7736d51ccd1001787252fc242d |
| fork PR 16 | 838499436fbe28701b26a81a8b3d16e1efc84f55 |
| upstream PR 3138 | 77ae0d202d45694c72f554c21a65f684f42b94c6 |

All three share src/ouroboros/orchestrator/playtest.py blob
`be891ce9903e7acbedffd3dfd6bdee49ddea94db` and identical verify_shell.py and
core/project_env.py. The helper extracts those files by commit and skips
package initializers. It never edits the checkout. The proposal prioritizes
the single terminal note at the expense of one older diagnostic at capacity.
It also covers the step budget and explicit stop branches by construction.
Only the CDP timeout was exercised at capacity.

## Reproduce from the repository root

Requires those git objects, POSIX shell, tar, patch, Python 3.12 with Pillow
and installed headless Chromium. Fetch missing objects from the corresponding
PR refs and check their hashes against the table. No browser is downloaded.
Use a disposable environment with a working Chromium sandbox by default.

```sh
d=tests/conformance/play_0412
"$d/check.sh" main normal edge crowded     # fails on crowded
"$d/check.sh" proposal normal edge crowded # passes in a temporary copy
"$d/check.sh" 16                           # full matrix, crowded last
"$d/check.sh" 3138                         # same expected failure
"$d/check.sh" proposal                     # full matrix with owner.patch
```

For an installed launcher, insert `--browser /absolute/path/to/launcher`
after the revision. The measured environment had no usable Chromium sandbox.
Only for this reviewed, synthetic loopback fixture in an isolated disposable
runner, the launch adapter used temporary HOME and the following command.
Do not use this exception with external or untrusted content.

```sh
exec /usr/bin/chromium --no-sandbox --host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE 127.0.0.1" "$@"
```

## Evidence and limits

The JSON plan stands in for a model reply. No model, visual reviewer,
completion pass or user site participates. parse_play_script and play execute
the real local HTTP server, pipe, Chromium input, isolated frame counter and
PNG saves. Observers delegate to the original call, frame_notes and save_in
and rethrow timeouts. No CDP response or screenshot is fabricated.

Each PNG encodes [submitted nonce, animation tick, resumed document, finish]
in the red channel. The nonce comes from the trusted form submission before
Save. ArrowRight marks finish only after submission. The oracle reads these
pixels independently of notes. Tick counts span screenshot overhead as well
as the timed step. They are not compositor presentation measurements.

| Case | Signal checked |
| --- | --- |
| normal | Nonce before Save, advancing ticks, finish only in last PNG |
| omit | Without Enter all three PNGs lack receipt and finish despite a clean report |
| slow | 215 ms busy work per tick, under 10 fps with empty baseline at least 30, app warning |
| missing | Reload inside wait, new document with persisted nonce, no rate across worlds and no zero-fps inference |
| stop | Event set 350 ms after receipt save, stop note, no later PNG |
| timeout | Save blocks 3.2 s, real mouse dispatch exceeds shortened 1.8 s call limit (default 20 s) |
| edge / crowded | Same timeout after 19 / 20 focus warnings, require explicit terminal reason |

A missing sample and a healthy rate can both yield no frame notes. The raw
observer distinguishes them. Timing is load-sensitive. No default-duration
hang, GPU performance, full application startup or downstream verdict is tested.
The fixture is opt-in and independent of the unit suite.

observations.jsonl contains the measured per-case records (Chromium
156.0.8078.79, Python 3.12.14, Pillow 13.0.0). Notes are deduplicated for
display, count retains the original length. The two PRs each passed 7/8,
main passed 2/3 targeted cases, and the temporary proposal passed 8/8.
All three unpatched runs failed only the crowded terminal-note assertion.
