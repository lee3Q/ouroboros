# Offline checks for the Seed job harness

Run from the root of this branch in a fresh trusted checkout on x86-64 Linux
with GCC, seccomp filters, ptrace of children, merged /usr, Git, dash, Bash,
tee, Python 3.12 and uv. Keep the scratch directory on an executable filesystem
with a short path without spaces. Use a full clone of the fork.

## Provision first

Only this step needs Git and package downloads. Both dependency profiles
use the same locked inputs across the two product revisions. Neither installs
the project. The Claude SDK distribution may contain a provider executable.

```bash
set -euo pipefail
work=$(mktemp -d)
main=0a73acfb96435c7736d51ccd1001787252fc242d
pr=ed3a2faff6d51f5f5b89d967fe5c9f385fca8636
replay=b155d05ab44f6382268739a71437ec35d72c74d4
j1=b1c46fa8f3654e0b09ae1631af464b088de91cb7
git fetch --no-tags --refmap= origin "$pr" "$replay"
test "$(git rev-parse "$pr^")" = "$main"
git diff --exit-code "$j1" HEAD -- src tests/integration tests/conftest.py pyproject.toml uv.lock
git diff --exit-code "$main" "$pr" -- pyproject.toml uv.lock
for label in main pr replay; do
    mkdir "$work/$label"
    git archive "${!label}" | tar -x -C "$work/$label"
done
UV_PROJECT_ENVIRONMENT="$work/jenv" uv sync --locked --python 3.12 --no-install-project --extra mcp
UV_PROJECT_ENVIRONMENT="$work/senv" uv sync --locked --python 3.12 --no-install-project --extra claude
```

## Run offline

```bash
python3.12 -I tests/conformance/q1_guard/run.py "$work"
```

Append `j1` for the short check or select individual cases from the list below.
No pytest plugins are autoloaded. Each case starts with a fresh HOME, private
PATH, closed extra descriptors and piped output. The supervisor applies
no-new-privileges and seccomp before the first Python exec. ptrace follows
fork, vfork and clone. Losing the tracer kills traced processes. A missing
tracer cannot authorize a traced syscall. There is no unguarded fallback.

The preflight expects exit 126, ten traced denials, EPERM from execveat
and io_uring_setup, and a working socketpair. Two synthetic executable files
would write a marker. PATH and absolute calls must all fail before that write.
IPv4, IPv6, UDP, Unix socket, invalid connect and a forked IPv4 attempt must
fail before networking. No destination is supplied. The harness never starts
on a control mismatch. During cases all socket and connect calls are denied,
including loopback. AF_UNIX creation, missing git/ps probes and login shell
recovery are counted as optional denials. Other traced denials fail the run.
The two direct seccomp errno rules above do not increment trace counts.

* `j1` runs the original four modes against real job handlers, SQLite,
  sessions, Git, Seed and shell workers. The handler passes its patched
  create_agent_runtime into create_agent_runtime_async. Local AgentMessage
  transport replaces model work. The two-name PATH inside the test alone
  cannot constrain absolute execution or sockets.
* `e1-pr` runs 21 SDK contract cases with the installed types and synthetic
  query streams. `sdk-main` and `sdk-pr` run the replay retry probe. Expected
  (input, output, total, synthetic cost) changes from (0, 0, 0, None)
  to (12, 5, 17, 0.375).
* `mcp-main` and `mcp-pr` run check.py with the real local stdio server,
  CLI adapter, early rejection at 0.21, closure at 0.03 and Seed round trip.
  The wrapper invokes the source CLI entry point. The hash-checked replay
  fixture uses a fixed interpreter shebang instead of env lookup. No live CLI
  is required. The original run.sh combines setup and execution and is not
  invoked. Packaging and unrelated argument checks are outside this scope.

This protects against accidental calls in these reviewed inputs. Trust the
checkout, scratch files, dependencies, system tools and kernel. No filesystem
sandbox or defense against hostile code, interpreter abuse, concurrent
path/argument replacement, or privileged helpers is claimed. Pipes and
socketpair remain available. Counts describe these invocations only. They
cannot establish what happened in an earlier exploratory session.
