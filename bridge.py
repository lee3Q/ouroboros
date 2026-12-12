import subprocess as sp, sys
from pathlib import Path
h=Path(__file__).resolve().parent
q=Path.home()/"q"
q.mkdir()
sp.run(["tar","-xC",q],input=sp.check_output(["git","archive","0a73acfb96435c7736d51ccd1001787252fc242d","src"]),check=True)
sp.run([sys.executable,h/"ledger.py"],check=True)
sp.run([sys.argv[1],h/"hud.py"],check=True)
