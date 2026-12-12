# Approved Seed response fidelity

M4 `936990398e015fd8281d680f99a2d8465760e809` includes F2
`716b5ae98823cc3782669090c0b5e478b547af88`. The approval path returns
from `GenerateSeedHandler._from_manifest` before session-context dispatch.
M4 emits a literal U+0085 that PyYAML reads as U+0020. The approved
response now uses allow_unicode=False so the reader decodes the original
code point. Previously folded files cannot distinguish a lost NEL from
an intentional space. Regenerate them from the original approved inputs.

## One-minute review

Compare [before.jsonl](before.jsonl) with [after.jsonl](after.jsonl).
The restore control should be identical. In the NEL case, I3 supplies
`Keep A\u0085B verbatim.` and direct U1 save/load preserves it in both runs.
Before the fix the parsed SDK result, coordinator contract, runner input,
five completion prompts and evaluation queue carry the space. With the fix
they preserve U+0085. The last line in all three file executions changes
from `A B` to `A\u0085B`. Stage 1 checks coverage only and accepts both.

[contract.py](contract.py) compares literal approved wording against the
existing Auto extractor, safe_load, Seed.model_validate and sourced scope.
Expect exact code points, order and multiplicity for accepted values.
A criterion with outer whitespace still requires review. The manifest
digest binds the supplied sheet only. It cannot authenticate a person or
discover an omitted requirement. The serializer experiment in
[scalars.py](scalars.py) compares 336 values per mode. ASCII escaping
avoids folding but makes non-ASCII YAML longer and harder to read.

## Replay

Use a full Git clone with Linux, libseccomp, patch, Bash, Python 3.12 and uv.
From the repository root, fetch the public harness and its pinned inputs.

```bash
i3=7f11ae5cc8307a387a82c1eb2bcb4d7a3fad0f42
git fetch --no-tags origin "$i3"
git fetch --no-tags origin $(git show "$i3:experiments/i3-0505/pins")
uv sync --python 3.12 --frozen --no-install-project --extra mcp
bash tools/approval_yaml/replay.sh
```

I3 prepare.sh checks the temporary source overlays against pinned blobs,
including U1 `7eb77449fbd5d7c75fd4198a517349d6fd8275fb`.
The temporary harness patch adds real SDK stdio generation alongside
job lookup. It selects restore and NEL only. The harness passes the same
Seed to F1 coordination and the #5/#19 completion path. The coordinator,
prompt builders, completion loop, SQLite job store and coverage pipeline
run locally. Slice results, coordinator replies, successful execution
handler, writer, reviewer and queue are doubles. This tests delivery,
not model judgment. No Stage 2 or 3 runs.

The inherited guard restricts the test child and descendants via seccomp
(socket, connect, io_uring_setup), temporary HOME and provider PATH stubs.
It checks for stub attempts. It does not audit arbitrary absolute exec paths.

The same contract suite runs twice. M4 must fail only the NEL case
(8 passed), then all 9 must pass with the fix. The fixed checkout also
runs 66 related unit tests, 109 pinned overlay tests and the M4 SDK
probe including a float. The independent PyYAML comparison expects
42/336 changed values with allow_unicode=True and 0/336 with False.
Only restore and NEL go through the full targeted stdio replay.
