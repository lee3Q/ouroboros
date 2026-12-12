import asyncio
import hashlib
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace

import pexpect

script = Path(__file__).resolve()
f = json.loads(script.with_name("fixture.json").read_text())
sid = "interview_20260116_120000"
path = Path("interview_" + sid + ".json")
idx = "first_question_selected_indices"
pres = "first_question_presentation"


class Provider:
    def __init__(self):
        self.n = 0

    async def complete(self, messages, config):
        from ouroboros.core.types import Result

        if config.role == "ambiguity":
            label = "S"
            content = json.dumps(
                {
                    k + "_clarity_" + suffix: v
                    for k in ["goal", "constraint", "success_criteria"]
                    for suffix, v in [("score", 0.3), ("justification", "Missing scope")]
                }
            )
        else:
            label = "Q"
            content = f["questions"][self.n % 2]
            self.n += 1
        with open("calls", "a") as log:
            log.write(label)
        return Result.ok(SimpleNamespace(content=content))


def cli():
    import ouroboros.providers as providers

    providers.create_llm_adapter = lambda *_args, **_kwargs: Provider()
    from ouroboros.cli.main import app

    app(
        args=["init", "start", "--resume", sid, "--state-dir", ".", "--llm-backend", "codex"],
        prog_name="ouroboros",
    )


def terminal():
    out = io.StringIO()
    child = pexpect.spawn(
        sys.executable, [str(script), "cli"], encoding="utf8", timeout=18, dimensions=(40, 150)
    )
    child.logfile_read = out
    n = 0
    while True:
        i = child.expect_exact(
            [
                "Your response",
                "Continue with more questions?",
                "Proceed to generate Seed specification?",
                pexpect.EOF,
            ]
        )
        if i == 3:
            break
        if i == 0:
            n += 1
            child.expect_exact(">")
            if n == 1 or n == 2 and case == "finish":
                child.send(f["reply"] + "\r")
            else:
                child.sendcontrol("c")
        else:
            child.sendline("n")
        if n > 3:
            raise RuntimeError(out.getvalue())
    child.close()
    t = out.getvalue()
    if os.getenv("TRACE"):
        print(t, file=sys.stderr)
    return child.exitstatus, t


def calls():
    return Path("calls").read_text() if Path("calls").exists() else ""


def digest(b):
    return hashlib.sha256(b).hexdigest()[:16]


async def probe():
    from ouroboros.bigbang.interview import InterviewEngine, InterviewRound, InterviewState
    from ouroboros.mcp.tools.authoring_handlers import InterviewHandler

    provider = Provider()
    engine = InterviewEngine(llm_adapter=provider, state_dir=Path.cwd(), model="synthetic")
    multi = mode == "multi"
    choice = dict(f["presentation"], multi_select=multi)
    stale = case in ("stale", "revision")
    selection = case in ("pending", "renew")
    pending = stale or selection or case in ("plain", "base")
    answer = f["answers"][multi]
    indices = [2, 1] if multi and case not in ("same", "unbound") else None
    r = InterviewRound(
        round_number=1,
        question=choice["question"],
        first_question_presentation=choice,
        user_response=None if pending else answer,
        first_question_selected_indices=None if pending else indices,
    )
    state = InterviewState(interview_id=sid, initial_context="Export a roster", rounds=[r])
    assert (await engine.save_state(state)).is_ok
    data = json.loads(path.read_bytes())
    first = data["rounds"][0]

    def swap():
        first[pres]["choices"] = ["Name", "City", "Email"]

    if fmt == "legacy":
        data.pop("persistence_revision", None)
        first.pop("provenance", None)
        if not first.get(idx):
            first.pop(idx, None)
        if not multi:
            first[pres].pop("multi_select", None)
    if case == "plain":
        first.pop(pres)
    if case == "changed":
        swap()
    if fmt == "legacy" or case == "changed":
        path.write_text(json.dumps(data))
    if case == "broken":
        path.write_bytes(path.read_bytes()[:-9])
    before = path.read_bytes()
    code, t = terminal()
    after = path.read_bytes()
    errors = []

    def check(ok, key):
        if not ok:
            errors.append(key)

    reject = case == "broken" or case == "changed" and multi
    guard = pending and case != "plain"
    qs = [q for q in f["questions"] if q in t]
    guide = [
        k
        for k in [
            "Answer the pending choice in the MCP host",
            "Failed to load interview",
            "Interview interrupted",
            "Interview completed!",
            "Continue with more questions?",
            "Proceed to generate Seed specification?",
        ]
        if k in t
    ]
    row = {
        "id": "/".join([target, fmt, mode, case]),
        "exit": code,
        "cli": calls(),
        "questions": qs,
        "guide": guide,
        "bytes": [digest(before), digest(after)],
        "errors": errors,
    }
    if reject or guard:
        check(
            code == 1
            and (
                (
                    "Failed to load interview"
                    if reject
                    else "Answer the pending choice in the MCP host"
                )
                in guide
            ),
            "notice",
        )
        check(not calls() and not qs and "Your response" not in t, "unexpected prompt/call")
        check(before == after, "rewrite")
    else:
        done = case == "finish"
        check(
            code == 0 and ("Interview completed!" if done else "Interview interrupted") in guide,
            "exit",
        )
        check(
            calls() == ("QQS" if done else "QQ")
            and qs == f["questions"]
            and t.count("Your response") == 2,
            "dialog",
        )
        check(
            ("Continue with more questions?" in guide) == done
            and ("Proceed to generate Seed specification?" in guide) == done,
            "controls",
        )
        check(before != after, "missing write")
    if stale or selection:
        handler = InterviewHandler(
            interview_engine=engine, llm_adapter=provider, data_dir=Path.cwd()
        )
        try:
            shown = await handler.handle({"session_id": sid})
            check(
                shown.is_ok
                and shown.value.meta.get(pres) == choice
                and not calls()
                and path.read_bytes() == after,
                "MCP display",
            )
            if case == "stale":
                swap()
                path.write_text(json.dumps(data))
            payload = f[mode]
            if case in ("revision", "renew"):
                writer = (await engine.load_state(sid)).value
                old = writer.persistence_revision
                swap()
                writer.rounds[0] = InterviewRound.model_validate(first)
                assert (await engine.save_state(writer)).is_ok
                data = json.loads(path.read_bytes())
                assert data["persistence_revision"] != old
                row["advanced"] = True
                if case == "renew":
                    new = path.read_bytes()
                    shown = await handler.handle({"session_id": sid})
                    check(
                        shown.is_ok
                        and shown.value.meta.get(pres) == data["rounds"][0][pres]
                        and not calls()
                        and path.read_bytes() == new,
                        "redisplay",
                    )
                    payload = (
                        {"selected_first_choices": [3, 1]}
                        if multi
                        else {"selected_first_choice": 3}
                    )
                    indices = [3, 1] if multi else None
            submitted = path.read_bytes()
            res = await handler.handle({"session_id": sid, **payload})
            ok = res.is_ok and not res.value.is_error
            row.update(
                mcp=calls()[len(row["cli"]) :],
                accepted=ok,
                submission=digest(submitted),
                final=digest(path.read_bytes()),
            )
            if stale:
                check(not ok and not row["mcp"] and path.read_bytes() == submitted, "stale consent")
            else:
                check(ok and row["mcp"] == "Q", "selection")
        finally:
            await handler.close()
    if case == "broken":
        return row
    raw = json.loads(path.read_bytes())
    rounds = raw["rounds"]
    row.update(
        history=[[x["question"], x.get("user_response"), x.get(idx)] for x in rounds],
        status=raw["status"],
    )
    loaded = await engine.load_state(sid)
    check(loaded.is_ok != reject, "reload")
    if reject:
        return row
    allowed = {
        "rounds",
        "status",
        "persistence_revision",
        "updated_at",
        "requirement_input_revision",
        "ambiguity_score",
        "ambiguity_breakdown",
        "completion_candidate_streak",
    }
    row["delta"] = sorted(k for k in set(data) | set(raw) if data.get(k) != raw.get(k))
    check(set(row["delta"]) <= allowed, "unrelated edit")
    if case == "plain":
        check(rounds[0]["question"] == choice["question"], "plain replaced")
    elif case != "base":
        expected = InterviewState.model_validate(data).rounds[0].model_dump(mode="json")
        if selection:
            expected["user_response"] = answer
            expected[idx] = indices
        check(
            InterviewRound.model_validate(rounds[0]).model_dump(mode="json") == expected,
            "first round",
        )
        extra = (
            []
            if stale
            else [[f["questions"][0], None, None]]
            if selection
            else [[q, f["reply"], None] for q in f["questions"][: 2 if case == "finish" else 1]]
        )
        check(row["history"][1:] == extra, "later rounds")
        check(raw["status"] == ("completed" if case == "finish" else "in_progress"), "status")
    return row


def matrix():
    def git(*args):
        return subprocess.check_output(["git", *args], cwd=script.parents[2])

    for key in ["18", "10"]:
        assert git("merge-base", f["base"], f[key]).decode().strip() == f["base"]
    results = []
    for name in ["base", "18", "18+10"]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            subprocess.run(
                ["tar", "xf", "-", "-C", tmp],
                input=git("archive", f["base" if name == "base" else "18"], "src"),
                check=True,
            )
            if name == "18+10":
                subprocess.run(
                    ["git", "apply", "-"],
                    input=git("diff", f["base"], f["10"], "--", "src"),
                    cwd=tmp,
                    check=True,
                )
            cases = (
                [("current", "single", "base")]
                if name == "base"
                else [(a, b, c) for a in f["formats"] for b in f["modes"] for c in f["cases"]]
                + [("legacy", "single", "plain"), ("legacy", "multi", "unbound")]
                + [("legacy", b, c) for b in f["modes"] for c in ("revision", "renew")]
            )
            for spec in cases:
                if len(sys.argv) > 1 and not any(
                    key in "/".join((name, *spec)) for key in sys.argv[1:]
                ):
                    continue
                with tempfile.TemporaryDirectory() as home:
                    env = {
                        "HOME": home,
                        "PATH": os.path.dirname(sys.executable) + ":/usr/bin:/bin",
                        "PYTHONPATH": str(root / "src"),
                        "TERM": "xterm",
                        "PROMPT_TOOLKIT_NO_CPR": "1",
                        "NO_COLOR": "1",
                        "TRACE": os.getenv("TRACE", ""),
                    }
                    proc = subprocess.run(
                        [sys.executable, script, "probe", name, *spec],
                        env=env,
                        cwd=home,
                        stdout=subprocess.PIPE,
                        stderr=None if env["TRACE"] else subprocess.STDOUT,
                        timeout=55,
                    )
                    if proc.returncode:
                        raise RuntimeError(proc.stdout.decode()[-1500:])
                    result = (Path(home) / "row").read_text()
                    print(result, flush=True)
                    results.append(json.loads(result))
    if not results:
        raise SystemExit("No matching cases")
    if any(r["errors"] for r in results):
        raise SystemExit(1)


if __name__ == "__main__":
    if sys.argv[1:2] == ["cli"]:
        cli()
    elif sys.argv[1:2] == ["probe"]:
        target, fmt, mode, case = sys.argv[2:]
        Path("row").write_text(json.dumps(asyncio.run(probe())))
    else:
        matrix()
