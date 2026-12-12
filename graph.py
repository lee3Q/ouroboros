import subprocess as sp,os,json
os.environ['GIT_DIR']=os.path.abspath('objects.git')
def git(*a):return sp.check_output(['git',*a],text=True).strip()
pins=dict(x.split() for x in open('pins'))
assert len(set(pins.values()))==len(pins)==11
graph={}
for k,s in pins.items():
    sha,tree,*parents=git('show','-s','--format=%H %T %P',s).split()
    assert sha==s
    anc=[n for n,t in pins.items() if n!=k and sp.call(['git','merge-base','--is-ancestor',t,s])==0]
    base=git('merge-base',pins['main'],s)
    graph[k]=dict(sha=s,tree=tree,parents=parents,ancestors=anc,base=base,subject=git('show','-s','--format=%s',s),delta=git('rev-list','--reverse',base+'..'+s).split())
    print(k,anc,base[:8],len(graph[k]['delta']),graph[k]['subject'])
    print(git('diff','--name-only',s+'^',s,'--','src'))
json.dump(graph,open('graph.json','w'),indent=2)
