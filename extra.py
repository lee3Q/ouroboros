import sys,os,tempfile,subprocess as sp
from pathlib import Path
if len(sys.argv)==1:
    here=Path.cwd()
    with tempfile.TemporaryDirectory() as t:
        for exe in ('claude','codex','opencode'):
            p=Path(t)/exe
            p.write_text('#!/bin/sh\necho blocked >> "$HOME/block"\nexit 126\n')
            p.chmod(0o700)
        (Path(t)/'git').symlink_to('/usr/bin/git')
        for profile in ('claude','mcp'):
            env=dict(HOME=t,PATH=t,TMPDIR=t,DO_NOT_TRACK='1',LANG='C.UTF-8',PYTHONPATH=str(here/'trees/full/src')+os.pathsep+str(here/'trees/full'),PYTHONPYCACHEPREFIX=str(here/'bytecode'),PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
            sp.run([here/profile/'bin/python',Path(__file__).resolve(),profile],cwd=t,env=env,check=True,timeout=90)
        assert not (Path(t)/'block').exists()
    sys.exit()
from barrier import guard
guard()
def audit(event,args):
    if event in ('subprocess.Popen','os.exec','os.system','os.posix_spawn') and args[0] not in ('git',sys.executable):raise PermissionError(event)
sys.addaudithook(audit)
import pytest
base=Path(__file__).parent/'trees/full/tests'
names=['unit/providers/test_claude_sdk_types_contract.py','unit/bigbang/test_interview_usage_ledger.py'] if sys.argv[1]=='claude' else ['integration/mcp/test_sdk_schema_errors.py','unit/auto/test_seed_yaml_roundtrip.py','unit/orchestrator/test_auto_reapproval.py']
sys.exit(pytest.main(['-p','pytest_asyncio.plugin','-q','-c','/dev/null','--noconftest','--asyncio-mode=auto','-p','no:cacheprovider',*[str(base/f) for f in names]]))
