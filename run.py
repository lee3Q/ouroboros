import subprocess as sp, os, sys, tempfile, json, concurrent.futures
from pathlib import Path
here=Path.cwd()
def run(args):
    label,envname,mode=args
    src=here/'trees'/label/'src'
    with tempfile.TemporaryDirectory() as t:
        root=Path(t)
        (root/'.ouroboros').mkdir(); (root/'.ouroboros/shell-env.json').write_text('{}')
        for exe in ('git','ps'): (root/exe).symlink_to('/usr/bin/'+exe)
        for n in ('codex','claude','claude-code','copilot','gemini','openai'):
            p=root/n
            p.write_text('#!/bin/sh\necho "$0" >> "$HOME/attempts"\nexit 126\n')
            p.chmod(0o700)
        env=dict(DO_NOT_TRACK='1',PATH=t,HOME=t,TMPDIR=t,LANG='C.UTF-8',PYTHONPATH=str(src),PYTHONPYCACHEPREFIX=str(here/'bytecode'),PYTHONNOUSERSITE='1')
        sp.run(['/usr/bin/git','init','-q'],cwd=t,env=env,check=True)
        cmd=[str(here/envname/'bin/python'),str(here/'probe.py'),mode]
        res=sp.run(cmd,cwd=t,env=env,capture_output=True,text=True,timeout=75)
        log=here/'logs'/('-'.join(args)+'.log')
        log.write_text(res.stdout+'\n'+res.stderr)
        data=[json.loads(l[4:]) for l in res.stdout.splitlines() if l.startswith('I2> ')]
        return dict(row=label,env=envname,mode=mode,rc=res.returncode,blocked_cli=(root/'attempts').exists(),checks=data)
if __name__=='__main__':
    Path('logs').mkdir(exist_ok=True)
    tasks=[(k,env,mode) for k,v in json.load(open('trees.json')).items() if 'tree' in v and (not sys.argv[1:] or k in sys.argv[1:]) for env,mode in [('mcp','core'),('claude','sdk')]]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        for row in pool.map(run,tasks):
            print(json.dumps(row,ensure_ascii=True),flush=True)
