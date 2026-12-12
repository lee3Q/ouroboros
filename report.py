import json
from pathlib import Path
g=json.load(open('graph.json'))
trees=json.load(open('trees.json'))
rows=list(map(json.loads,open('results.jsonl')))
assert len(trees)==25 and len(rows)==50 and all(r['rc']==0 and not r['blocked_cli'] for r in rows)
assert trees['full']['tree']=='b8b0354c223484b9eee37d161ae5b3272c504419'
lines=['row tree recheck reapproval unicode coverage sdk ledger root mcp play']
for k,t in trees.items():
    def check(env):
        r,=[r for r in rows if r['row']==k and r['env']==env]
        assert not any('error' in x for x in r['checks']),r
        return {x['name']:x for x in r['checks']}
    m=check('mcp');s=check('claude')
    a=m['plain'];u=m['unicode'];l=s['ledger'];r=s['root'];c=m['coverage']
    w=m['wire']; b=s['wire'];init,bad,ok=w['rows']
    assert init=='2025-11-25' and bad['tool_error'] and bad['rpc_error'] is None and not ok['tool_error'] and ok['rpc_error'] is None and ok['runs']==0
    assert not w['forced'] and w['exit']==0 and not w['stderr_leak']
    assert b['v2_missing'] and b['rows']==['EOFError'] and b['exit']==1 and not b['forced']
    assert m['types']['clean'] and m['types']['content']=='검수 완료'
    assert l['old_empty'] and not l['leak'] and l['calls']==4 and l['answer']=='선택\x85원문' and l['answers']==['어떤 파일을 쓸까요?']*3
    assert r['calls']==[True,True] and r['snapshot'].endswith('team A')
    assert c['normal']==1 and a['roundtrip'] and a['remerge']
    assert m['complete']['shots']==['01-before.png','02-after.png'] and not m['complete']['end']
    p=m['timeout']
    assert p['shots']==['01-before.png'] and p['closed'] and not p['errors'] and p['notes']==20
    def current(x,value):
        return x['exact'] and sorted(x['current'])==[['acceptance_criteria',3,value],['constraints',3,value]] and x['prompts']==[[1,2,True,True]]*2
    observed=[all(a['prompts'][1][2:]),current(a,'첫번째 CSV'),current(u,'첫번째\x85CSV\u2028나\u2029e\u0301🪴') and u['roundtrip'] and u['remerge'],c['mixed'] is None,s['sdk']['cost']==0.25 and 'total_tokens=7,' in s['sdk']['usage'] and s['sdk']['options']=='ClaudeAgentOptions',l['known']==0.25 and l['unknown'] is True and l['events']==[[0.,dict(input_tokens=0,output_tokens=0,total_tokens=0)],[None,None],[0.25,dict(input_tokens=4,output_tokens=3,total_tokens=7)]] and r['known']==0.25,r['canonical'] and r['identity'] and r['read']==r['snapshot'],not bad['leak'] and not w['log_leak'] and bad['text']=='Input schema validation failed (required) at $.answers[0].answer',p['focus'] and p['end']==['the page stopped answering at step 2 (type "메모")']]
    included=set(t['tips'])
    for n in t['tips']:included.update(g[n]['ancestors'])
    expected=[n in included for n in '5 19 U1 C5 20 E2 D1 M2 P3'.split()]
    assert observed==expected,(k,observed,expected)
    lines.append(' '.join([k,t['tree'],*('Y' if x else '-' for x in observed)]))
print('\n'.join(lines))
matrix='\n'.join(lines)+'\n'
if Path('matrix.txt').exists(): assert Path('matrix.txt').read_text()==matrix
else: Path('matrix.txt').write_text(matrix)
cross=list(map(json.loads,open('cross.out')))
assert [r['tree'] for r in cross]==['full','20','full','main','full']
assert all(r['content'] for r in cross)
assert [(r['before'],r['after'],r['count'],r['known']) for r in cross]==[(False,True,1,.5),(True,False,None,None),(False,False,0,0),(True,False,None,None),(False,False,0,0)]
print('Reproduced limitation: main and #20 rewrites remove usage_ledger.')
extra=Path('extra.out').read_text()
assert '29 passed' in extra and '32 passed' in extra and 'failed' not in extra
print(extra)
