"""Replay interview creation and resume in separate processes, with HTTP intercepted."""

import asyncio
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

DOC = Path("docs/중첩 경로/요구 사항.md")
SID = "interview_" + "a" * 16
MARKERS = {"A": "PUBLIC_CONTENT_573AE1", "B": "PUBLIC_CONTENT_8BC420", "C": "PUBLIC_CONTENT_03FAD9"}
ANSWER = "PUBLIC_ANSWER_119D"


def guard(event, args):
    if event in {
        "socket.connect",
        "socket.getaddrinfo",
        "socket.sendto",
        "subprocess.Popen",
        "os.system",
    }:
        (Path.home() / "blocked").write_text(event)
        raise RuntimeError(event)


async def worker(base, mode, phase):
    import anthropic
    import httpx2

    from ouroboros.bigbang.interview import InterviewEngine
    from ouroboros.core.initial_context import resolve_initial_context_input
    from ouroboros.core.project_identity import ProjectIdentity
    from ouroboros.mcp.tools.authoring_handlers import InterviewHandler
    from ouroboros.providers.anthropic_adapter import AnthropicAdapter

    root = base / "작업 A" / "같은 이름"
    other = base / "작업 B" / "같은 이름"
    assert Path.cwd() == (root.parent / "ambient" if phase == "start" else other)
    bodies = []

    def transport(request):
        assert request.url.path == "/v1/messages"
        body = json.loads(request.content)
        bodies.append(json.dumps(body, ensure_ascii=False))
        return httpx2.Response(
            200,
            json={
                "id": "msg_public",
                "type": "message",
                "role": "assistant",
                "model": body["model"],
                "content": [{"type": "text", "text": "What should the first milestone deliver?"}],
                "stop_reason": "end_turn",
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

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
        engine = InterviewEngine(
            state_dir=base / mode, model="claude-sonnet-4-6", llm_adapter=adapter
        )
        plugin = mode == "plugin"
        handler = InterviewHandler(
            interview_engine=engine,
            llm_adapter=adapter,
            llm_backend="anthropic",
            **({"agent_runtime_backend": "opencode", "opencode_mode": "plugin"} if plugin else {}),
        )
        cwd = str(root) if mode == "absolute" else "../같은 이름"
        args = (
            {"cwd": cwd, "initial_context": str(DOC), "interview_id": SID}
            if phase == "start"
            else {"cwd": str(other), "session_id": SID}
        )
        try:
            result = await handler.handle(args)
        finally:
            await handler.close()
        assert result.is_ok, result.error
        reply = result.value
        assert not reply.is_error and reply.meta["session_id"] == SID, reply
        assert args["cwd"] == (cwd if phase == "start" else str(other))
        state = (await engine.load_state(SID)).value
        assert state.initial_context == (root / DOC).read_text()
        assert len(bodies) == (0 if plugin else 1)
        if plugin:
            assert reply.meta["dispatch_mode"] == "plugin"
        else:
            assert MARKERS["A"] in bodies[0]
            if phase == "resume":
                assert ANSWER in bodies[0]
        for text in [*bodies, str(reply), state.model_dump_json()]:
            assert MARKERS["B"] not in text and MARKERS["C"] not in text
        (primary,) = state.codebase_paths
        assert primary["role"] == "primary"
        saved = primary["path"]
        if phase == "start":
            if plugin:
                assert reply.meta["_subagent"]["context"]["cwd"] == saved
                return
            state.record_answer(state.rounds[-1].question, ANSWER)
            if mode == "legacy":
                primary["path"] = "../같은 이름"
            assert (await engine.save_state(state)).is_ok
            return
        # Independent reads using product APIs. Resume itself uses the snapshot.
        identity = ProjectIdentity.from_root(saved, require_exists=True)
        document = resolve_initial_context_input(str(DOC), cwd=saved).value
        print(
            mode, "HTTP", len(bodies), "snapshot A", "root", identity.project_root, "read", document
        )
        if mode == "legacy":
            assert saved == "../같은 이름"
            assert identity.project_root == str(other) and MARKERS["B"] in document
        else:
            assert identity.project_root == saved == str(root)
            assert document == state.initial_context


def replay(base):
    stub = base / "bin"
    stub.mkdir()
    for name in ("codex", "claude", "opencode"):
        path = stub / name
        path.write_text('#!/bin/sh\necho blocked >> "$HOME/blocked"\nexit 126\n')
        path.chmod(0o700)
    a = base / "작업 A" / "같은 이름"
    b = base / "작업 B" / "같은 이름"
    ambient = a.parent / "ambient"
    for key, root in zip("ABC", (a, b, ambient), strict=True):
        (root / DOC).parent.mkdir(parents=True)
        (root / DOC).write_text(f"Build a calendar for {MARKERS[key]}.")
        (root / ".git").mkdir()
        (root / ".git/HEAD").write_text("ref: refs/heads/main\n")
    env = {
        "HOME": str(base),
        "PATH": str(stub),
        "DO_NOT_TRACK": "1",
        "PYTHONPATH": os.environ.get("PYTHONPATH") or str(Path.cwd() / "src"),
    }
    failed = []
    for mode in ("absolute", "legacy", "relative", "plugin"):
        for phase, cwd in (("start", ambient), ("resume", b)):
            cmd = [sys.executable, str(Path(__file__).resolve()), str(base), mode, phase]
            if subprocess.run(cmd, cwd=cwd, env=env, check=False).returncode:
                failed.append((mode, phase))
                break
    assert not (base / "blocked").exists()
    assert not failed, failed


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    if len(sys.argv) == 1:
        with TemporaryDirectory() as tmp:
            replay(Path(tmp).resolve())
    else:
        sys.addaudithook(guard)
        asyncio.run(worker(Path(sys.argv[1]), *sys.argv[2:]))
