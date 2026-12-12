from pathlib import Path
import hashlib,subprocess as sp,json,os
def git(*args):
    return sp.check_output(['git','--git-dir=objects.git',*args],text=True).strip()
for item in json.load(open('graph.json')).values():
    assert git('show','-s','--format=%H %T %P',item['sha']).split()==[item['sha'],item['tree'],*item['parents']]
count=0
for name,record in json.load(open('trees.json')).items():
    d=Path('trees')/name
    paths=set()
    for line in git('ls-tree','-r',record['tree'],'--','src','pyproject.toml').splitlines():
        header,path=line.split('\t')
        mode,kind,oid=header.split()
        p=d/path
        data=os.readlink(p).encode() if p.is_symlink() else p.read_bytes()
        assert hashlib.sha1(b'blob '+str(len(data)).encode()+b'\0'+data).hexdigest()==oid,(name,path)
        paths.add(p)
        count+=1
    assert paths=={p for p in (d/'src').rglob('*') if (p.is_file() or p.is_symlink()) and p.suffix!='.pyc'}|{d/'pyproject.toml'}
print(count,'blob matches, 11 pins')
