import os,sys,subprocess as sp,json,tempfile
from pathlib import Path
if len(sys.argv)==1:
    here=Path.cwd()
    with tempfile.TemporaryDirectory() as t:
        for exe in ('claude','codex'):
            p=Path(t)/exe
            p.write_text('#!/bin/sh\necho blocked >>"$HOME/block"\nexit 126\n')
            p.chmod(0o700)
        for i,tree in enumerate(('full','20','full','main','full')):
            env=dict(HOME=t,PATH=t,TMPDIR=t,DO_NOT_TRACK='1',LANG='C.UTF-8',PYTHONPATH=str(here/'trees'/tree/'src'),PYTHONPYCACHEPREFIX=str(here/'bytecode'))
            sp.run([here/'claude/bin/python',Path(__file__).resolve(),str(i),tree],cwd=t,env=env,check=True,timeout=30)
        assert not (Path(t)/'block').exists()
    sys.exit()
from barrier import guard
guard()
def audit(event,args):
    if event in ('subprocess.Popen','os.system','os.exec','os.posix_spawn'):raise PermissionError(event)
sys.addaudithook(audit)
import asyncio
from unittest.mock import patch
import claude_agent_sdk as sdk
from ouroboros.bigbang.interview import InterviewEngine
from ouroboros.providers.claude_code_adapter import ClaudeCodeAdapter
async def run():
    e=InterviewEngine(ClaudeCodeAdapter(),Path.cwd(),model='claude-sonnet-4-6')
    step=int(sys.argv[1])
    path=e._state_file_path('bridge')
    if step==0:
        path.write_text(json.dumps(dict(interview_id='bridge',initial_context='보존\x85테스트')))
    if step==3:path.write_bytes(Path('original.json').read_bytes())
    before='usage_ledger' in json.loads(path.read_text())
    s=(await e.load_state('bridge')).unwrap()
    if step==0:
        async def query(**kwargs):
            yield sdk.ResultMessage(subtype='success',duration_ms=1,duration_api_ms=1,is_error=False,num_turns=1,session_id='unused',result='어떤 형식?',total_cost_usd=0.5,usage={'input_tokens':8,'output_tokens':1})
        with patch.object(sdk,'query',query):
            question=(await e.ask_next_question(s)).unwrap()
        (await e.record_response(s,'한글\u2028🪴',question)).unwrap()
    (await e.save_state(s)).unwrap()
    if step==0:Path('original.json').write_bytes(path.read_bytes())
    l=getattr(s,'usage_ledger',None)
    print(json.dumps(dict(step=step,tree=sys.argv[2],before=before,after='usage_ledger' in json.loads(path.read_text()),known=l.known_cost_usd if l else None,count=len(l.events) if l else None,content=s.initial_context=='보존\x85테스트' and s.rounds[0].user_response=='한글\u2028🪴')))
asyncio.run(run())
