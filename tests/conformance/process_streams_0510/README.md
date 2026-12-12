# CLI pipe backpressure regression

## One-minute review

On Linux with Python 3.12, libseccomp.so.2, /proc and a checkout at the fix,
run from the repository root. Only dependency setup needs network access.

```sh
uv sync --python 3.12 --frozen --no-install-project
d=tests/conformance/process_streams_0510
.venv/bin/python -I "$d/probe.py"
.venv/bin/python -I "$d/probe.py" --adjacent
```

Inspect the order of the two reader tasks and the prompt drain in
`CodexCliLLMAdapter._complete_once`. The control and duplex cases must both
print `written True events 27 timeout False`. Only the intentionally blocked
peer should time out. The early exit has zero events by design. Expect PASS
and 25 selected tests, including 70% coverage decisions and conflicting stderr.

## Reproduce the failures

With the base object available, reuse the same probe against its archived source.

```sh
base=0a73acfb96435c7736d51ccd1001787252fc242d
before=$(mktemp -d)
mkdir -p "$before/$d"
git archive "$base" src | tar -x -C "$before"
cp "$d"/*.py "$before/$d/"
.venv/bin/python -I "$before/$d/probe.py"
.venv/bin/python -I "$before/$d/probe.py" --early-only
```

Both commands failed on the base with 65,536-byte pipes. The small prompt
passed. With an extra 256 KiB, the adapter awaited stdin drain before reading
either output. The child filled the output buffers before reading stdin.
The deadline fired with zero callbacks and no completed-write flag.
Separately, closing stdin early raised BrokenPipeError during drain.
The fixed path drains both outputs during prompt delivery under the same
deadline and returns exit 29 with the child's diagnostic in the early case.

## What the assertions cover

* An absolute `cli_path` selects a Python fixture. The adapter, subprocess
  launch, pipes, callbacks, JSONL parser, deadline and termination are real.
  No output file is written, so the final agent message exercises the stdout
  fallback. Each large case alternates 24 flushed records per pipe, each
  carrying 8192 ASCII filler bytes. The probe checks actual pipe capacities.
  Total child output across all cases stays below 1 MiB per stream.
* After the ready callback, an atomic write contains a full callback event
  and a partial JSON line ending halfway through the four-byte seedling.
  Only its callback releases the remaining bytes via FIFO. The final line
  has no LF except when checking partial output on timeout. The two peers
  must both reach ready before either proceeds. Each callback sequence is
  compared in full. Exit 23 closes stdout first and checks all stderr lines.
  The other large cases close stderr first. A blocked FIFO read holds the
  timeout child after its marker. Check SIGTERM, partial content and PID
  disappearance. No sleeps, busy loops or descendant processes.
* The probe clears inherited environment variables, restricts PATH to
  rejecting stubs, audits process launches and denies socket and connect
  syscalls with inherited seccomp rules. Adjacent tests additionally use
  Python -c for local mechanical checks and simulated adapter transports.
  Limits are 1 GiB address space and 15 CPU seconds per process, 30 seconds
  wall clock per probe, 2 seconds per completion and a 10-second outer guard.
* The incremental decoder replaces malformed input. This probe splits valid
  UTF-8 on stdout. It checks a multibyte stderr tail without forcing a read
  boundary there. The 50 MiB stream guards and 100,000-character final
  response clamp are out of range here. Success responses do not expose
  stderr. No live backend, orchestrator runtime, MCP or job manager is tested.
