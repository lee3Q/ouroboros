"""Match actual pytest reports by full node ID and compare the two profiles."""

from collections import Counter
from pathlib import Path
import re

if not __debug__:
    raise SystemExit("assertions required")


def read(label):
    rows = {}
    for row in Path(label + ".tsv").read_text().splitlines():
        node, outcome, phase = row.split("\t")
        assert node not in rows and (phase == "call" or outcome == "skipped"), node
        rows[node] = outcome
    return rows


def errors(label):
    log = Path(label + ".log").read_text()
    blocks = re.split(r"(?m)^_+ .* _+$", log)[1:]
    nodes = [n for n, v in read(label).items() if v == "failed"]
    assert nodes == re.findall(r"(?m)^FAILED (.+)$", log)
    result = {}
    for n, b in zip(nodes, blocks, strict=True):
        if "No module named 'mcp.server.mcpserver'" in b:
            e = "ModuleNotFoundError(mcp.server.mcpserver)"
        elif "validation error for TextContent" in b:
            e = "ValidationError(TextContent.type)"
        elif "PermissionError: [Errno 1]" in b:
            e = "PermissionError(EPERM)"
        elif "ProjectIdentityUnavailableError: Git query failed" in b:
            e = "ProjectIdentityUnavailableError"
        else:
            assert re.search(r"(?m)^E   (AssertionError|assert )", b), n
            e = "AssertionError(identity path)"
        result[n] = e
    return result


assert read("rawm").keys() == read("cr").keys()
assert Counter(read("rawm").values()) == {"passed": 305, "failed": 327, "skipped": 12}
assert Counter(read("cr").values()) == {"passed": 282, "failed": 350, "skipped": 12}
m, c = errors("rawm"), errors("cr")
assert len(m) == 327 and len(c) == 350 and m.items() <= c.items()
assert {**read("br"), **read("direct")} == dict.fromkeys(read("basefixed"), "failed")
assert Counter(read("basefixed").values()) == {"passed": 3}
assert Counter(read("bclaude").values()) == {"failed": 2}
assert read("bmcp") == dict.fromkeys(read("bclaude"), "passed")
fixed, legacy = read("mcp"), read("claude")
# The SDK-only module is skipped at collection in the MCP profile.
assert Counter(fixed.values()) == {"passed": 3814, "failed": 2, "skipped": 25}
assert Counter(legacy.values()) == {"passed": 3823, "failed": 25, "skipped": 14}
assert "2 failed, 3814 passed, 26 skipped" in Path("mcp.log").read_text()
units = set(Path("i4/units").read_text().splitlines())
units.add("tests/integration/test_checkpoint_plan.py")
assert units - {n.split("::")[0] for n in fixed} == {
    "tests/unit/providers/test_claude_sdk_types_contract.py"
}
assert units == {n.split("::")[0] for n in legacy}
pair = read("bparent")
assert len(pair) == 2 and set(pair.values()) == {"failed"} and pair.keys() <= m.keys()
assert read("bown") == read("ownm") == read("ownc") == dict.fromkeys(pair, "passed")
assert {n for n in fixed if fixed[n] == "failed"} == pair.keys()
assert {n for n in legacy if legacy[n] == "failed"} == pair.keys() | (
    c.keys() - m.keys()
)
assert {n: e for n, e in errors("claude").items() if n not in pair} == {
    n: c[n] for n in c.keys() - m.keys()
}
for label in ("mcp", "claude"):
    assert Path(label + ".blocked").read_text().splitlines() == ["codex version"]
    assert (
        "local bind=19 connect=9 denied_connect=0" in Path(label + ".log").read_text()
    )
groups = Counter()
print("nodeid", "raw_mcp2", "raw_claude1", "change", "mcp2", "claude1", sep="\t")
for n, e in sorted(c.items()):
    if n not in m:
        assert read("rawm")[n] == "passed"
        group = "MCP2" if e.startswith("Module") else "TextContent"
        change = "separate MCP2 profile"
    elif "/test_play" in n:
        assert e.startswith("Permission")
        group, change = "HTTP", "127.0.0.1 TCP"
    else:
        assert "/test_runner.py" in n or "/test_routing_contract_resume.py" in n
        group, change = "Git", "git init + private TMPDIR"
    groups[group] += 1
    if n in pair:
        change = "parent repo -> git init tmp_path"
        print(n, m[n], e, change, "failed -> passed", "failed -> passed", sep="\t")
        continue
    assert fixed[n] == "passed" and legacy[n] == ("passed" if n in m else "failed")
    print(
        n,
        m.get(n, "passed"),
        e,
        change,
        fixed[n],
        legacy[n] if n in m else "failed (unsupported)",
        sep="\t",
    )
assert groups == {"Git": 316, "HTTP": 11, "MCP2": 22, "TextContent": 1}
