# Interview project context conformance

The oracle requires A and B to retain exactly their own initial document.
Each HTTP question body must contain its own content, assumption and approval
markers, plus the saved answer on the second question. Reject any foreign
marker in state, replies or requests, including those of ambient project C.
An in-memory negative control appends B's approval to A and must be rejected.

## Inputs and pinned results

| Source | Git object | Contract |
| --- | --- | --- |
| main | 0a73acfb96435c7736d51ccd1001787252fc242d | standard |
| fork #4 | 748db281200117a4c39be4172676cb600b7b3804 | starter and selected |
| fork #8 | 0ffbdafcb6aafc7c2b911d107dedb67ff7eccd6d | standard |
| upstream #3057 | f772363773442eb46b604247410c12eeab441b08 | standard |
| upstream #3143 | d388b3cb006d3d14cb68dc3f94624c83d4440607 | standard |

`core/initial_context.py` resolves an explicit relative file against cwd.
It reads Markdown, .markdown, .txt and .rst directly. YAML has separate PM
seed handling. This probe uses only docs/중첩 경로/요구 사항.md and assumes
no ranking, ancestor search or discovery of arbitrary files.
`bigbang/explore.py` classifies a Git marker with HEAD and visible docs as
brownfield on standard heads. Fork #4 exempts this small documentation tree
by default (starter), and counts it with include_documentation=True (selected).

## Replay

Use Python 3.12 and the main dependencies plus anthropic 2.3.0 (httpx2).
Run from the repository root in a disposable environment.

```sh
uv sync --frozen --no-dev --python 3.12
uv pip install anthropic==2.3.0
p=tests/conformance/project_context_0413/probe.py
.venv/bin/python "$p"
.venv/bin/python "$p" --strict-root             # expected exit 1 on pinned main
.venv/bin/python "$p" --strict-root --absolute  # exit 0
```

For each locally available object above, set sha and contract from the table.
Repeat for each #4 contract. SOURCE should point into the extracted tree.

```sh
tree=$(mktemp -d)
git archive "$sha" src | tar -x -C "$tree"
PYTHONPATH="$tree/src" .venv/bin/python "$p" --contract "$contract"
PYTHONPATH="$tree/src" .venv/bin/python "$p" --contract "$contract" --absolute --strict-root
```

## Observations and proposed change

All six contract rows (counting #4 twice) passed both content runs.
Each run starts A and B from C, resumes pending B then A without a request,
records answers via InterviewState.record_answer and InterviewEngine.save_state,
then resumes A then B from the opposite project. InterviewHandler.handle
performs start and both resumes using disk state. The real AnthropicAdapter
and SDK serialize four requests per run. Only HTTP transport returns a fixed
question. No provider network, answer scoring, CLI, plugin or seed generation
is exercised. Assumptions and approvals are document text. This does not
test automatic answer inference or structured seed approval.

On all brownfield runs with relative A, the saved primary path
`../같은 이름` resolves to A at start and B under B's cwd. The strict check
interprets that metadata in the probe. The interview itself retains A's
snapshot and does not reopen B's document. Starter has no primary path.
Passing absolute A prevents drift with the same content results.

Proposed owner change, unimplemented: capture an absolute cwd at start
before resolving input and detecting the project, then persist that same
absolute primary in both dispatch paths. Preserve symlink semantics and
avoid rebasing existing relative state against a resume directory. Verify
with --strict-root and the absolute control. This is a portability check,
not evidence of cross-project transmission.
