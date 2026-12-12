"""Run as a standalone process with a disposable home and no network."""

import argparse
import asyncio
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

DOC = Path("docs/중첩 경로/요구 사항.md")
IDS = {"a": "interview_" + "a" * 16, "b": "interview_" + "b" * 16}
TOKENS = {
    k: [f"PUBLIC_{field}_{nonce}" for field in ("CONTENT", "ASSUMPTION", "APPROVAL")]
    for k, nonce in zip("abc", ("573AE1", "8BC420", "03FAD9"), strict=True)
}
ANSWER = {"a": "PUBLIC_REPLY_4521", "b": "PUBLIC_REPLY_7812"}


def check(key, text, required=True):
    for other, markers in TOKENS.items():
        if other != key:
            for marker in markers + [ANSWER.get(other, "UNUSED_C_REPLY")]:
                assert marker not in text, (key, "foreign", marker)
        elif required:
            assert all(marker in text for marker in markers), (key, "missing context")


async def run(base, options):
    import anthropic
    import httpx2

    import ouroboros
    from ouroboros.bigbang.interview import InterviewEngine
    from ouroboros.mcp.tools.authoring_handlers import InterviewHandler
    from ouroboros.providers.anthropic_adapter import AnthropicAdapter

    print("SOURCE", Path(ouroboros.__file__).resolve())
    roots = {k: base / f"작업 공간 {k}" / "같은 이름" for k in TOKENS}
    roots["c"] = roots["a"].parent / "ambient"
    drift = []
    for key, root in roots.items():
        (root / DOC).parent.mkdir(parents=True)
        (root / ".git").mkdir()
        (root / ".git/HEAD").write_text("ref: refs/heads/main\n")
        content, assumption, approval = TOKENS[key]
        (root / DOC).write_text(
            f"Build {content}. Assume {assumption}. Require approval {approval}."
        )
    try:
        check("a", (roots["a"] / DOC).read_text() + TOKENS["b"][2])
    except AssertionError as exc:
        assert exc.args[0] == ("a", "foreign", TOKENS["b"][2])
    else:
        raise AssertionError("oracle missed contamination")

    bodies = []

    def transport(request):
        assert request.url.path == "/v1/messages"
        payload = json.loads(request.content)
        bodies.append(json.dumps(payload, ensure_ascii=False))
        return httpx2.Response(
            200,
            json={
                "id": "msg_public",
                "type": "message",
                "role": "assistant",
                "model": payload["model"],
                "content": [{"type": "text", "text": "What should the first milestone deliver?"}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    data = base / "sessions"
    adapter = AnthropicAdapter(api_key="public-placeholder")
    async with httpx2.AsyncClient(
        transport=httpx2.MockTransport(transport), trust_env=False
    ) as client:
        adapter._client = anthropic.AsyncAnthropic(
            api_key="public-placeholder",
            http_client=client,
            base_url="https://fixture.invalid",
            max_retries=0,
        )
        engine = InterviewEngine(state_dir=data, model="claude-sonnet-4-6", llm_adapter=adapter)
        for phase in ("start", "pending", "resume"):
            for key in "ab" if phase != "pending" else "ba":
                sid = IDS[key]
                other = roots["b" if key == "a" else "a"]
                os.chdir(roots["c"] if phase == "start" else other)
                cwd = (
                    os.path.relpath(roots[key])
                    if key == "a" and not options.absolute
                    else str(roots[key])
                )
                args = (
                    {"initial_context": str(DOC), "interview_id": sid, "cwd": cwd}
                    if phase == "start"
                    else {"session_id": sid, "cwd": str(other)}
                )
                handler = InterviewHandler(
                    interview_engine=engine, llm_adapter=adapter, llm_backend="anthropic"
                )
                if options.contract == "selected":
                    assert hasattr(handler, "include_documentation")
                    handler.include_documentation = True
                before = len(bodies)
                try:
                    result = await handler.handle(args)
                finally:
                    await handler.close()
                assert result.is_ok, result.error
                reply = result.value
                assert not reply.is_error and reply.meta["session_id"] == sid, reply
                check(key, str(reply), False)
                assert len(bodies) - before == int(phase != "pending"), (phase, len(bodies))
                state = (await engine.load_state(sid)).value
                assert state.interview_id == sid
                check(key, state.model_dump_json())
                assert state.initial_context == (roots[key] / DOC).read_text()
                assert state.is_brownfield == (options.contract != "starter")
                if state.is_brownfield:
                    (primary,) = state.codebase_paths
                    assert primary["role"] == "primary"
                    path = Path(primary["path"]).resolve()
                    if phase == "start" or options.absolute or key == "b":
                        assert path == roots[key]
                    elif path != roots[key]:
                        # Interpret metadata only. The interview does not reopen the file.
                        assert path == other
                        drift.append((phase, key, primary["path"]))
                else:
                    assert not state.codebase_paths
                if phase == "pending":
                    question = state.rounds[-1].question
                    assert question in str(reply)
                    state.record_answer(question, ANSWER[key])
                    assert (await engine.save_state(state)).is_ok
                else:
                    check(key, bodies[-1])
                    if phase == "resume":
                        assert ANSWER[key] in bodies[-1]
                print(
                    "PASS",
                    phase,
                    key,
                    "brownfield",
                    state.is_brownfield,
                    "requests",
                    len(bodies) - before,
                )

    print("ROOT", drift or "no drift observed")
    if options.strict_root and drift:
        raise AssertionError(f"Relative primary now resolves to B: {drift}")


def guard(event, args):
    if event in {"socket.connect", "socket.getaddrinfo", "subprocess.Popen", "os.system"}:
        raise RuntimeError(event)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--contract", choices=["standard", "starter", "selected"], default="standard"
    )
    parser.add_argument("--absolute", action="store_true")
    parser.add_argument("--strict-root", action="store_true")
    options = parser.parse_args()
    sys.addaudithook(guard)
    with TemporaryDirectory() as tmp:
        os.environ.clear()
        os.environ.update(HOME=tmp, DO_NOT_TRACK="1", PATH=os.defpath)
        os.chdir(tmp)
        asyncio.run(run(Path(tmp), options))
        os.chdir(Path(tmp).parent)
