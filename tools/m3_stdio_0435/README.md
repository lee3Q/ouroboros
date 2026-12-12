# MCP stdio request lifecycle

Run from the repository root on Linux with Python 3.12 and uv. The first command may download dependencies. The second runs the offline probe with assertions enabled.

```sh
uv sync --frozen --no-default-groups --extra mcp --group mcp-test --python 3.12
.venv/bin/python -I tools/m3_stdio_0435/probe.py
```

## One-minute review

At base `0a73acfb96435c7736d51ccd1001787252fc242d`, both MCP packages are 2.3.0. Inspect `barriers` for the two interruption points and `exercise` for the client assertions. Look for `negative control: wrong response ID rejected` and the final PASS. Server diagnostics go to stderr. The observed IDs below follow discovery and tools/list. The probe learns IDs from received requests.

| Input to ouroboros_job_result | ID | Required observation |
| --- | --- | --- |
| job_normal | 3 | Exact text result/normal, matching job ID, completed terminal metadata and available result |
| job_wrong | 4 | Inject a copy of result/normal under unused-id. The resolver sees it, the ID check fails as intended and 4 remains pending. Send notifications/cancelled for unused-id. Release 4 and get result/wrong |
| job_peer | 5 | Keep open throughout 6–8. Only its own release returns result/peer |
| job_cancel | 6 | Caller cancellation sends notifications/cancelled for 6. Handler interrupted, settled without response |
| job_timeout | 7 | SDK read timeout raises REQUEST_TIMEOUT and sends cancellation for 7. Same interruption and silence |
| job_late | 8 | Pause at response write after removal from the in-flight map. Cancel caller, observe notification, release the original response. Resolver sees 8 with no waiter while 5 remains pending |
| job_close1 and job_close2 | 9, 10 | Exit fixture server with both reads gated. Both callers receive CONNECTION_CLOSED |
| Fresh client and server, same database | 3, 4 | Read job_normal and job_cancel successfully. No replay of pending RPCs |

The client checks all tool response IDs and bodies at the SDK resolver, including the injected frame and late arrival. Only 3, 4, 8 and 5 produce genuine tool replies on the first connection, in that order. Each call receives its own progress token and message. SQLite integrity and logical dumps agree after the control, after EOF and on the second connection. No product change was needed.

## Boundaries

* Real SDK Client and StdioServerParameters spawn the [product server](../../src/ouroboros/mcp/server/adapter.py) through a fixture entry point. The real [SDK tool dispatch](../../src/ouroboros/mcp/telemetry_boundary.py), [JobResultHandler](../../src/ouroboros/mcp/tools/job_handlers.py), JobManager.get_snapshot and EventStore read two synthetic events per handle from SQLite. No live worker, executor or provider is required.
* Instrumentation wraps the real store read after it returns, before the caller folds the events. It emits synthetic SDK progress there. This tests token routing, without claiming the handler emits progress itself. Fixture notifications release barriers or cause abrupt EOF. The extra wrong-ID reply is synthetic. The late reply uses the original product body. No replacement transport or product handler is used.
* Private SDK hooks in mcp.shared.jsonrpc_dispatcher observe dispatch, settlement and resolution. File polling waits for explicit markers. The one-second read deadline triggers the timeout case and the 30-second watchdog bounds hangs. Neither establishes silence. Exact frame accounting and completed dispatch do that. The SDK correlates numeric strings with integers, so the wrong ID is nonnumeric.
* The [job contract](../../docs/api/mcp.md) separates application handles from RPC IDs. Request cancellation can leave detached work alive. No JobManager.cancel, session completion, worker survival, automatic reconnect, process restart guarantee or behavior of other clients is tested.
* The runner clears environment credentials, uses a temporary home and PATH, checks both CLI stubs, and verifies Python audit denials of Internet socket creation and subprocess launch before importing product code. Only the fixture interpreter command is allowed from the client after guard installation. Extra blocked attempts fail the count. This is a Python-level guard. Native code outside audit coverage is out of scope. Both child PIDs must disappear after SDK teardown.
