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
