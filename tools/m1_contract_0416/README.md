# M1 · MCP input and error boundary

Run at the branch root on Linux with Git, Bash, tee, uv and Python 3.12.

```sh
uv run --python 3.12 --frozen --group mcp-test python tools/m1_contract_0416/probe.py
```

A pass requires both the baseline failure and successful redaction in a temporary copy. The committed product is unchanged. Dependencies may need downloading on first use. The probe runs offline after setup. It checks the committed product tree and the digest of [docs/api/mcp.md](../../docs/api/mcp.md) and hashes the four complete live input schemas (sorted keys, Python json.dumps). SDK 2.3.0 is locked. It never applies the proposal to the checkout.

## Reproduction and result

Send `ouroboros_job_result` with `{"note":"SYNTHETIC_M1_0416"}`. The missing required job_id is the defect trigger. The extra field is a canary, outside the documented interface. The tool must reject before dispatch. The baseline error text quotes the whole instance including the unrelated canary. A second control with `{}` fails on the same keyword. A saved synthetic completed handle returns the expected text and terminal metadata.

| Observation per fresh server | Base | SDK proposal |
|---|---:|---:|
| JSON-RPC pairs (discover, list, 34 calls) | 36 | 36 |
| Rejected before adapter dispatch | 15 | 15 |
| Replies containing the canary | 3 | 0 |
| File log canary occurrences | 5 | 0 |
| File log traceback headers | 22 | 9 |
| Extra stdout lines, response or stderr tracebacks, stderr canaries | 0 | 0 |
| Changes on rejected calls | 0 | 0 |
| Intentional successful registration changes | 1 | 1 |

The other two echoes are nested objects in project_status.limit and brownfield.desc. On all three, `result.isError=true` survives. For request 22 the proposed response contains the following fields (SDK metadata omitted).

```json
{"jsonrpc":"2.0","id":22,"result":{"isError":true,"content":[{"type":"text","text":"Tool schema validation failed (required)"}]}}
```

The SDK logs unexpected exceptions with a stack and renders str(exc) in content. JSON Schema ValidationError includes the rejected instance. The proposed adapter change maps it to the SDK's expected ToolError with only the schema keyword. The existing internal reference comparison in test_sdk_tool_lookup.py includes exact exception type and text. The shared server adapter is outside a dedicated input validator, so this is a review patch only. It also catches output-schema ValidationError at this boundary and loses field-level diagnostics. Review that scope and the SDK-specific import before adoption. No enum, type, required field or supported form changes.

## Contract and observations

The case table in probe.py pins input, schema keyword, dispatch and response expectations. The public API guide covers project status, job handles and scan scope. Additional parameter contracts come from tools/list, including the session_context description. Handler observations have weaker standing than documented rules.

* Project status returns a structured empty record for defaults and a Unicode workspace. Zero and an empty project directory fail in the handler. Boolean, fractional, string, null and object limits fail validation. JSON Schema accepts 1.0 as integer, while the handler requires a Python int and rejects it. This discrepancy persists.
* Brownfield scans only an empty synthetic directory. An unknown action fails the enum. Missing register path fails in the handler. A nonexistent scan directory is an environment control with valid arguments. Wrong-type registration before, and null update after, a real registration leave the database unchanged.
* Missing, null and numeric job IDs fail validation. An empty string reaches the handler and returns isError. Unknown ASCII and Unicode IDs return JSON-RPC -32603 with error.data.error_code job_handle_not_found. The guide fixes the application code and invalid, terminal, resultless details. The number is observed SDK behavior. No job is started.
* Seed uses the deterministic session_context route. Valid Unicode material generates a seed. Empty context asks two gap questions successfully. Neither input supplied gives a session error. Arrays as context, nested gate arrays and string force fail validation. The schema leaves context members unconstrained. An object goal is stringified and generates a seed. This pins a counterexample for review without endorsing a new input form.

## Method and limits

The real mcp.client.Client spawns a fresh server through StdioServerParameters. tee records both streams without changing frames. The product factory, stdio adapter, validators, handlers and SQLite stores are real. The child uses an empty environment plus explicit fixture settings, an isolated home and an empty local Git project. A Python audit hook blocks network connects and non-Git subprocess launches. No LLM, executor, transport mock, login, CLI bootstrap or live service is needed. The only job data is a preloaded pair of events. Dispatch counts use product start logs. All raw logs and frames expire with the temporary directory.

The state check compares SQLite logical dumps and project file hashes outside the fixture database and its sidecars after each response. It cannot infer rolled-back writes, transient in-memory changes or effects outside that scope. Nine file traces remain for other exceptions including ordinary handler and enum/item rejections. The marker check covers synthetic values, with no claim about arbitrary secrets. Four of 37 discovered tools are exercised. No lifecycle, completion, billing, installation, alternate transport or load tests are included.

## Remote revision pins

| Ref at inspection | Commit |
|---|---|
| Origin main and upstream main (tested) | `0a73acfb96435c7736d51ccd1001787252fc242d` |
| Fork MCP parameter contract (plugin benchmark rejection test only) | `faa7fc412771275070a1bae5ddc1ca1f77490728` |
| Fork PR 17 | `42a6beafd2b783b638ecc354b3534ec97806fc8c` |
| Fork PR 18 | `f500d67de966310c74ebfd2d4a5e66f2b9ccc316` |
| Upstream PR 3135 | `25701b9b87c4fd6861183200e7234258d6cb7525` |
| Upstream PR 3143 | `d388b3cb006d3d14cb68dc3f94624c83d4440607` |
| J1 | `b1c46fa8f3654e0b09ae1631af464b088de91cb7` |
| C6 | `8b3360bc36611c79983f624131c7c8f4f97cb075` |
| E2 | `56031c30e54848989f0c82ffcad9a10101e189be` |
| R8 | `b155d05ab44f6382268739a71437ec35d72c74d4` |

Non-main refs were checked for scope and overlap only. Local targeted pytest checks on temporary base and proposal trees each passed 31 tests (257 deselected).

```sh
python -m pytest -q tests/unit/mcp/server/test_sdk_tool_lookup.py tests/unit/mcp/server/test_adapter.py -k 'sdk_tool_lookup or test_real_fastmcp or test_sdk_failure_boundaries or test_sdk_call_preserves or test_required_parameter_default'
```
