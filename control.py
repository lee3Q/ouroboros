"""Diagnostic doubles only. No network exceptions."""
from pathlib import Path
from unittest.mock import Mock,patch
import pytest
original=Path.lstat
def stat(path,*args,**kw):
    if path==Path("/tmp/.git"):
        raise FileNotFoundError
    return original(path,*args,**kw)
base="tests/unit/orchestrator/test_"
with patch.object(Path,"lstat",stat),patch("http.server.ThreadingHTTPServer",
        return_value=Mock(server_address=("127.0.0.1",12345))):
    raise SystemExit(pytest.main(["-p","no:cacheprovider","-o","addopts=","-q","--tb=short",
        "-k","not test_the_app_is_served_only_from_its_own_directory",
        *(base+x+".py" for x in ["routing_contract_resume","runner","play_termination_0428","playtest"])]))
