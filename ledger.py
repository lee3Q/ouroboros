"""Offline SDK frames -> saved state -> explicit progress projection -> two cursors."""
import asyncio, json, os, sys, subprocess
from datetime import datetime, UTC
from pathlib import Path
from unittest.mock import patch
from ouroboros.bigbang.interview import InterviewEngine

async def run():
    home=Path.home()
    if len(sys.argv)>1:
        engine=InterviewEngine(None,home,model="offline")
        state=(await engine.load_state(sys.argv[1])).unwrap()
        (await engine.save_state(state)).unwrap()
        return
    from tests.unit.bigbang.test_interview_usage_ledger import terminal
    from ouroboros.providers.claude_code_adapter import ClaudeCodeAdapter
    from ouroboros.persistence.event_store import EventStore
    from ouroboros.events.base import BaseEvent
    import claude_agent_sdk as sdk
    attempts=iter([[terminal(0.125)], [terminal(0.375), ValueError("synthetic")]])
    async def query(**kwargs):
        for msg in next(attempts):
            if isinstance(msg,Exception): raise msg
            yield msg
    engine=InterviewEngine(ClaudeCodeAdapter(),home,model="claude-sonnet-4-6")
    state=(await engine.start_interview("Build a CSV exporter")).unwrap()
    with patch.object(sdk,"query",query):
        question=(await engine.ask_next_question(state)).unwrap()
        (await engine.record_response(state,"local.csv",question)).unwrap()
        path=(await engine.save_state(state)).unwrap()
        state=(await engine.load_state(state.interview_id)).unwrap()
        assert (await engine.ask_next_question(state)).is_err
    (await engine.save_state(state)).unwrap()
    data=json.loads(path.read_text())
    data["usage_ledger"]["future"]=17
    path.write_text(json.dumps(data))
    state=(await InterviewEngine(None,home,model="offline").load_state(state.interview_id)).unwrap()
    (await engine.save_state(state)).unwrap()
    ledger=state.usage_ledger
    assert json.loads(path.read_text())["usage_ledger"]["future"]==17
    assert [e.outcome for e in ledger.events]==["success","error"]
    assert ledger.known_cost_usd==0.5 and state.rounds[0].user_response=="local.csv"
    print("SDK success/error",ledger.known_cost_usd,flush=True)
    store=EventStore(f"sqlite+aiosqlite:///{home}/hud.db")
    await store.initialize()
    try:
        stamp=datetime(2026,1,1,tzinfo=UTC)
        await store.append(BaseEvent(type="orchestrator.session.started",aggregate_type="session",
            aggregate_id="sess",data=dict(execution_id="exec",seed_id="seed",start_time=stamp.isoformat())))
        kind="workflow.progress.updated"
        for i,e in enumerate(ledger.events):
            await store.append(BaseEvent(id=f"step{i}",timestamp=stamp,aggregate_id="exec",
                aggregate_type="execution",type=kind,consensus_id=str(e.event_id),
                data=dict(execution_id="exec",total_count=1,acceptance_criteria=[
                    dict(index=1,content=f"reported {e.outcome} {e.total_cost_usd}",status="pending")])))
        cursor=None
        for i,e in enumerate(ledger.events):
            row,=await store.query_execution_related_events("exec",kind,limit=1,
                chronological=True,cursor_after=cursor)
            assert row.id==f"step{i}" and row.consensus_id==str(e.event_id)
            cursor=(row.timestamp,row.id)
        assert not await store.query_execution_related_events("exec",kind,chronological=True,cursor_after=cursor)
    finally: await store.close()
    print("pages 2",flush=True)
    subprocess.run([sys.executable,__file__,state.interview_id],check=True,
        env=dict(os.environ,PYTHONPATH=str(home/"q"/"src")),cwd=home)
    old=json.loads(path.read_text())
    assert "usage_ledger" not in old and old["rounds"][0]["user_response"]=="local.csv"
    print("Q00 rewrite lost ledger")
asyncio.run(run())
