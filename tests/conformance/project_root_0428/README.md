# Interview primary root across process boundaries

Run from the patched checkout with Python 3.12. Install dependencies before the
offline replay. The probe is standalone and uses only generated public data.

```sh
uv sync --frozen --no-dev --python 3.12
uv pip install anthropic==2.3.0 httpx2==2.18.1
p=tests/conformance/project_root_0428/probe.py
base=$(mktemp -d)
git archive 0a73acfb96435c7736d51ccd1001787252fc242d src | tar -x -C "$base"
PYTHONPATH="$base/src" .venv/bin/python "$p"  # expected exit 1
PYTHONPATH="$PWD/src" .venv/bin/python "$p"  # expected exit 0
```

Each start runs from an ambient directory beside A. Each resume runs in B
with B as the explicit cwd. All three directories have a different marker in
`docs/중첩 경로/요구 사항.md`. A and B share the basename `같은 이름`.
The fixture loads the JSON state from disk in each process.

| Input | Baseline primary interpreted in B | Patched |
| --- | --- | --- |
| A absolute | A | A |
| `../같은 이름` | B | A |
| Plugin start with the same relative input | B | A |
| Simulated old relative JSON with missing base | B | B, unchanged |

The final two reads call `ProjectIdentity.from_root` and
`resolve_initial_context_input` independently on the saved primary.
The interview itself uses its saved A snapshot. Both runs kept foreign
document markers out of state, replies and request bodies. The legacy row
demonstrates why a downstream reader cannot recover A from that string alone.

The in-process route uses InterviewHandler, InterviewEngine, AnthropicAdapter
and the SDK. Only the HTTP transport supplies a fixed response. The probe
records the answer directly on the state and skips answer scoring. The plugin
route tests the delegation envelope and saved state without launching a child
agent. Worker processes receive a disposable home and a PATH of CLI blockers.
An audit hook rejects subprocesses, shell commands, DNS and outbound socket
calls. No live provider is required.

## Comparison inputs

R4 `e4dae9a30e8d995a87fa4b5784a14f8bac0e25dc` supplies the separate
two-session control in `tests/conformance/project_context_0413`. Its strict
relative check failed on baseline main and each brownfield head below.
Absolute controls passed. Both checks passed on patched main.

| Head | Commit |
| --- | --- |
| Fork #4 | `748db281200117a4c39be4172676cb600b7b3804` |
| Fork #8 | `0ffbdafcb6aafc7c2b911d107dedb67ff7eccd6d` |
| Upstream #3057 | `f772363773442eb46b604247410c12eeab441b08` |
| Upstream #3143 | `d388b3cb006d3d14cb68dc3f94624c83d4440607` |

For #4 the documentation-selected case has a primary. The default starter
case has none, so its passing checks do not establish root stability.
