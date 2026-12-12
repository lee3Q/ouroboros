import ctypes as c, errno, os, subprocess, sys, tempfile
from pathlib import Path
def guard():
    lib=c.CDLL("libseccomp.so.2")
    lib.seccomp_init.restype=c.c_void_p
    ctx=c.c_void_p(lib.seccomp_init(0x7fff0000))
    if not ctx: raise RuntimeError()
    for name in (b'socket',b'connect',b'io_uring_setup'):
        num=lib.seccomp_syscall_resolve_name(name)
        if num<0 or lib.seccomp_rule_add(ctx,0x50000|errno.EPERM,num,0):
            raise RuntimeError(name)
    if lib.seccomp_load(ctx): raise RuntimeError()
    lib.seccomp_release(ctx)
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    for name in ('codex','claude'):
        p=root/name
        p.write_text('#!/bin/sh\nexit 126\n')
        p.chmod(0o700)
    env=dict(HOME=tmp,PATH=tmp,LANG='C.UTF-8')
    guard()
    for name in ('codex','claude'):
        if subprocess.run([name],env=env,cwd=tmp).returncode!=126: raise RuntimeError(name)
    subprocess.run([sys.executable,'-I','-c',"""
import socket, asyncio
for f in (socket.AF_INET,socket.AF_INET6):
    try: s=socket.socket(f)
    except PermissionError as exc: assert exc.errno==1
    else: raise RuntimeError()
asyncio.run(asyncio.sleep(0))
print('child socket creation denied, asyncio OK')
"""],env=env,cwd=tmp,check=True,timeout=10)
    print('both PATH stubs returned 126')
