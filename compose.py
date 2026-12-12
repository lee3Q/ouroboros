import os, subprocess as sp, json, pathlib,itertools
from pathlib import Path
os.environ.update(GIT_DIR=str(Path('objects.git').resolve()),GIT_AUTHOR_NAME='Fixture',GIT_AUTHOR_EMAIL='test@example.invalid',GIT_COMMITTER_NAME='Fixture',GIT_COMMITTER_EMAIL='test@example.invalid',GIT_AUTHOR_DATE='2001-01-01T00:00:00Z',GIT_COMMITTER_DATE='2001-01-01T00:00:00Z')
g=json.load(open('graph.json'))
def git(*a):return sp.check_output(['git',*a],text=True).strip()
rows={}
def compose(label,keys):
    tips=[k for k in keys if not any(k in g[n]['ancestors'] for n in keys)]
    r=rows[label]=dict(inputs=keys,tips=tips,steps=[])
    s=g[tips[0]]['sha']
    for i,n in enumerate(tips[1:],1):
        t=g[n]['sha']
        p=sp.run(['git','merge-tree','--write-tree',s,t],capture_output=True,text=True)
        r['steps'].append(dict(left=s,right=t,base=git('merge-base',s,t),evidence=p.stdout.strip()))
        if p.returncode==1:
            r['conflict']=n
            print(label,p.stdout)
            return
        p.check_returncode()
        tree=p.stdout.splitlines()[0]
        if i<len(tips)-1:
            s=git('commit-tree',tree,'-p',s,'-p',t,'-m','Scratch ancestry only')
    r['tree']=tree if len(tips)>1 else g[tips[0]]['tree']
    d=Path('trees')/label
    d.mkdir(parents=True,exist_ok=True)
    sp.run(['tar','-x','-C',d],input=sp.check_output(['git','archive',r['tree'],'src','pyproject.toml']),check=True)
for k in g:compose(k,[k])
for pair in Path('pairs').read_text().split():
    compose(pair,pair.split('+'))
compose('full',list(g))
json.dump(rows,open('trees.json','w'),indent=2)
