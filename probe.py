from barrier import guard
guard()
import sys, os, socket, json, traceback, asyncio, subprocess as sp, threading
from pathlib import Path
from unittest.mock import patch
for family in (socket.AF_INET,socket.AF_INET6):
    try:socket.socket(family)
    except PermissionError:pass
    else:raise RuntimeError('socket filter missing')
def audit(event,args):
    if event in ('os.system','os.exec','os.posix_spawn','subprocess.Popen'):
        if args[0] not in (sys.executable,'git','ps','/usr/bin/ps'):
            print('REJECT',event,repr(args[0]),file=sys.stderr)
            raise PermissionError(event)
sys.addaudithook(audit)
def emit(name,**data):print('I2> '+json.dumps(dict(name=name,**data),ensure_ascii=True,default=str),flush=True)
async def check(fn):
    try:await fn()
    except Exception as e:
        traceback.print_exc()
        emit(fn.__name__,error=type(e).__name__,detail=str(e)[:300])
if sys.argv[1]=='cli':
    from ouroboros.cli.entrypoint import main
    sys.argv=['ooo','mcp','serve','--transport','stdio']
    main()
    sys.exit(0)
async def wire():
    mark='I2_PRIVATE_가'
    child=await asyncio.create_subprocess_exec(sys.executable,__file__,'cli',stdin=-1,stdout=-1,stderr=-1)
    err=asyncio.create_task(child.stderr.read())
    rows=[]
    async def rpc(i,method,params):
        msg=dict(jsonrpc='2.0',method=method,params=params)
        if i:msg['id']=i
        child.stdin.write((json.dumps(msg)+'\n').encode())
        await child.stdin.drain()
        if i:
            while True:
                line=await asyncio.wait_for(child.stdout.readline(),15)
                if not line:raise EOFError
                res=json.loads(line)
                if res.get('id')==i:return res
    try:
        a=await rpc(1,'initialize',dict(protocolVersion='2025-11-25',capabilities={},clientInfo=dict(name='fixture',version='1')))
        rows.append(a['result']['protocolVersion'])
        await rpc(None,'notifications/initialized',{})
        for i,name,args in [(2,'ouroboros_pm_interview',dict(answers=[{'question':mark}])),(3,'ouroboros_project_status',{})]:
            body=await rpc(i,'tools/call',dict(name=name,arguments=args))
            r=body.get('result',{})
            rows.append(dict(rpc_error=body.get('error'),tool_error=r.get('isError',False),leak=mark in json.dumps(body,ensure_ascii=False),text=(r.get('content') or [{}])[0].get('text','')[:160],runs=(r.get('structuredContent') or {}).get('run_count')))
    except Exception as exc:rows.append(type(exc).__name__)
    finally:
        child.stdin.close()
        forced=False
        try:await asyncio.wait_for(child.wait(),8)
        except TimeoutError:
            forced=True;child.kill();await child.wait()
        stderr=(await err).decode(errors='replace')
        print(stderr,file=sys.stderr)
        emit('wire',rows=rows,exit=child.returncode,forced=forced,stderr_leak=mark in stderr,log_leak=any(mark in p.read_text(errors='replace') for p in Path.cwd().rglob('*.log')),v2_missing='MCP SDK v2' in stderr)
async def usage():
    import claude_agent_sdk as sdk
    from ouroboros.bigbang.interview import InterviewEngine
    from ouroboros.providers.claude_code_adapter import ClaudeCodeAdapter
    from ouroboros.providers.base import CompletionConfig, Message, MessageRole
    adapter=ClaudeCodeAdapter()
    engine=InterviewEngine(adapter,Path.cwd(),model='claude-sonnet-4-6')
    path=engine._state_file_path('old')
    path.write_text(json.dumps(dict(interview_id='old',initial_context='한글 내보내기')))
    state=(await engine.load_state('old')).unwrap()
    await engine.save_state(state)
    old_empty='usage_ledger' not in json.loads(path.read_text())
    calls=[]
    seq=iter([(0.25,{'input_tokens':4,'output_tokens':3}),(0.,{'input_tokens':0,'output_tokens':0}),(None,None),(0.25,{'input_tokens':4,'output_tokens':3})])
    async def query(*,prompt,options):
        calls.append(type(options).__name__)
        cost,tokens=next(seq)
        frame=sdk.ResultMessage(subtype='success',duration_ms=1,duration_api_ms=1,is_error=False,num_turns=1,session_id='i2-hidden',result='어떤 파일을 쓸까요?',total_cost_usd=cost,usage=tokens)
        yield frame
        yield frame
    with patch.object(sdk,'query',query):
        result=await adapter.complete([Message(role=MessageRole.USER,content='형식?')],CompletionConfig(model='claude-sonnet-4-6',max_tokens=32))
        v=result.unwrap()
        emit('sdk',cost=v.raw_response.get('total_cost_usd'),usage=v.usage,options=calls[0])
        answers=[]
        for i in range(3):
            q=(await engine.ask_next_question(state)).unwrap()
            answers.append(q)
            if i==0:(await engine.record_response(state,'선택\x85원문',q)).unwrap()
            (await engine.save_state(state)).unwrap()
            state=(await engine.load_state('old')).unwrap()
    l=getattr(state,'usage_ledger',None)
    emit('ledger',old_empty=old_empty,calls=len(calls),answers=answers,answer=state.rounds[0].user_response,events=[(e.total_cost_usd,e.usage) for e in l.events] if l else None,known=l.known_cost_usd if l else None,unknown=l.has_unknown_cost if l else None,leak='i2-hidden' in path.read_text())
async def approval():
    from ouroboros.auto.adapters import save_seed,load_seed
    from ouroboros.auto.answerer import AutoAnswer,AutoAnswerer,AutoAnswerSource
    from ouroboros.auto.ledger import REQUIRED_SECTIONS,LedgerEntry,LedgerSource,LedgerStatus,SeedDraftLedger
    from ouroboros.auto.ledger_seed import synthesize_seed_from_ledger,with_ledger_carryover
    from ouroboros.auto.requester import requester_answer
    from ouroboros.orchestrator.completion_pass import build_recheck_prompt
    from ouroboros.orchestrator.runner import build_system_prompt
    for k,a in enumerate(['첫번째 CSV','첫번째\x85CSV\u2028나\u2029e\u0301🪴']):
        q='출력 형식?'
        l=SeedDraftLedger.from_goal('Build an offline report viewer.')
        updates=[]
        for s in REQUIRED_SECTIONS:
            if s=='goal':continue
            e=LedgerEntry(s+'.mode','pending',LedgerSource.ASSUMPTION,0.6,LedgerStatus.DEFAULTED)
            l.add_entry(s,e)
            if s in ('constraints','acceptance_criteria'):updates.append((s,e))
        draft=AutoAnswer('pending',AutoAnswerSource.ASSUMPTION,0.6,updates)
        vals=[a,'대신 PDF',a]
        for i,v in enumerate(vals,1):
            AutoAnswerer().apply(requester_answer(draft,v,i,question=q),l,question=q)
        file=Path('ledger.json')
        file.write_text(json.dumps(l.to_dict()))
        l=SeedDraftLedger.from_dict(json.loads(file.read_text()))
        seed=with_ledger_carryover(synthesize_seed_from_ledger(l),l)
        restored=load_seed(save_seed(seed,seeds_dir=Path.cwd()/str(k)))
        merged=with_ledger_carryover(restored,l)
        answers=restored.requester_answers
        prompts=[build_system_prompt(restored,context_pack_enabled=False),build_recheck_prompt(restored)]
        emit('unicode' if k else 'plain',raw=[r.answer for r in answers],exact=[r.answer for r in answers]==vals,roundtrip=restored.to_dict()==seed.to_dict(),remerge=merged.to_dict()==seed.to_dict(),current=[[d.section,d.round_number,r.answer] for r in answers for d in getattr(r,'decisions',[]) if d.status=='confirmed'],prompts=[[p.count("Current ['constraints'/"),p.count("History ['constraints'/"),'대신 PDF' in p, '첫번째' in p] for p in prompts])
async def play():
    from ouroboros.orchestrator import playtest as p
    site=Path('site').resolve()
    site.mkdir()
    (site/'index.html').write_text('<input>')
    for mode in ('complete','timeout'):
        class Pipe:
            closed=False
            def __init__(self,*a):
                self.dialogs=[f'd{i}' for i in range(24)]
                self.events=[]
            def call(self,method,params=None,session=None):
                if method=='Runtime.evaluate':return {'result':{'value':False}}
                if method=='Input.insertText' and mode=='timeout':raise TimeoutError()
                return dict(targetId='t',sessionId='s',data='cG5n')
            def close(self):Pipe.closed=True
            def kill(self):pass
        scenario=p.PlayScript(page='index.html',steps=({'shot':'before'},{'type':'메모'},{'shot':'after'}))
        with patch('http.server.ThreadingHTTPServer') as server,patch.object(p,'_Pipe',Pipe),patch.object(p,'LOAD_SETTLE_SECONDS',0):
            server.return_value.server_address=('127.0.0.1',1)
            r=p.play(site,scenario,site/mode,'unused',threading.Event())
        emit(mode,notes=len(r.notes),end=[n for n in r.notes if 'stopped' in n],focus=any('focus' in n for n in r.notes),errors=r.errors,shots=[f.name for f in r.shots if f.exists()],closed=Pipe.closed)
async def coverage():
    from ouroboros.evaluation.mechanical import parse_coverage_from_output as parse
    emit('coverage',normal=parse('TOTAL 25 0 100%'),mixed=parse('TOTAL 25 0 100%\n| **TOTAL** | **8** | **6** | **25%** |'))
async def root():
    import claude_agent_sdk as sdk
    from ouroboros.bigbang.interview import InterviewEngine
    from ouroboros.mcp.tools.authoring_handlers import InterviewHandler
    from ouroboros.providers.claude_code_adapter import ClaudeCodeAdapter
    from ouroboros.core.project_identity import ProjectIdentity
    from ouroboros.core.initial_context import resolve_initial_context_input
    home=Path.cwd()
    for name in ['A','B']:
        d=home/name/'문서'
        d.mkdir(parents=True)
        (d/'.git').mkdir(); (d/'.git/HEAD').write_text('ref: refs/heads/main\n')
        (d/'brief.md').write_text('Render offline invoices for team '+name)
    adapter=ClaudeCodeAdapter()
    engine=InterviewEngine(adapter,home/'state',model='claude-sonnet-4-6')
    sid='interview_'+'b'*16
    calls=[]
    async def query(**kw):
        calls.append('team A' in str(kw))
        yield sdk.ResultMessage(subtype='success',duration_ms=1,duration_api_ms=1,is_error=False,num_turns=1,session_id='i2',result='Which format?',total_cost_usd=0.125,usage={'input_tokens':1,'output_tokens':3})
    try:
        with patch.object(sdk,'query',query):
            for name in ('A','B'):
                os.chdir(home/name)
                h=InterviewHandler(interview_engine=engine,llm_adapter=adapter,llm_backend='claude')
                try:
                    args=dict(cwd='./문서',initial_context='brief.md',interview_id=sid) if name=='A' else dict(cwd=str(home/'B'/'문서'),session_id=sid)
                    reply=(await h.handle(args)).unwrap()
                    if reply.is_error:raise ValueError(reply.text_content[:200])
                finally:await h.close()
                state=(await engine.load_state(sid)).unwrap()
                if name=='A':
                    state.record_answer(state.rounds[-1].question,'CSV\x85문서')
                    (await engine.save_state(state)).unwrap()
            saved=state.codebase_paths[0]['path']
            root=ProjectIdentity.from_root(saved,require_exists=True).project_root
            doc=resolve_initial_context_input('brief.md',cwd=saved).unwrap()
            ledger=getattr(state,'usage_ledger',None)
            emit('root',canonical=saved==str(home/'A'/'문서'),identity=root==str(home/'A'/'문서'),snapshot=state.initial_context,read=doc,calls=calls,known=ledger.known_cost_usd if ledger else None)
    finally:os.chdir(home)
async def types():
    from ouroboros.mcp.types import MCPToolResult, MCPContentItem,ContentType
    from ouroboros.mcp.tools.run_evaluate_chain import is_evaluable_run_result
    meta=json.loads(json.dumps(dict(status='completed',completion_pass=dict(status='clean',playtest='clean'))))
    result=MCPToolResult((MCPContentItem(ContentType.TEXT,text='검수 완료'),),meta=meta)
    emit('types',clean=is_evaluable_run_result(result),content=result.text_content)
async def start():
    for f in ([approval,coverage,play,types,wire] if sys.argv[1]=='core' else [usage,root,wire]):await check(f)
asyncio.run(start())
