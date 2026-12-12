"""No provider binaries or remote addresses are used by these controls."""

import ctypes
import errno
import os
from pathlib import Path
import socket
import subprocess


def rejected(call, *args):
    try:
        call(*args)
    except OSError as error:
        if error.errno == errno.EPERM:
            return
        raise
    raise RuntimeError("guard did not reject probe")


for family in (socket.AF_INET, socket.AF_INET6, socket.AF_UNIX):
    rejected(socket.socket, family, socket.SOCK_STREAM)
rejected(socket.socket, socket.AF_INET, socket.SOCK_DGRAM)
libc = ctypes.CDLL(None, use_errno=True)
for nr in (42, 322, 425):  # connect, execveat, io_uring_setup with invalid arguments
    if libc.syscall(nr, -1, 0, 0, 0, 0) != -1 or ctypes.get_errno() != errno.EPERM:
        raise RuntimeError("syscall probe failed")
for name in ("codex", "claude"):
    stub = Path.cwd() / name
    stub.write_text("#!/bin/sh\necho reached > reached\n")
    stub.chmod(0o700)
    rejected(subprocess.run, [str(stub)])
    os.environ["PATH"] = str(Path.cwd())
    rejected(subprocess.run, [name])
if Path("reached").exists():
    raise RuntimeError("executed sentinel")
left, right = socket.socketpair()
with left, right:
    left.sendall(b"x")
    if right.recv(1) != b"x":
        raise RuntimeError("socketpair unavailable")
child = os.fork()
if child == 0:
    rejected(socket.socket, socket.AF_INET, socket.SOCK_STREAM)
    os._exit(0)
if os.waitpid(child, 0)[1] != 0:
    raise RuntimeError("child escaped guard")
print("PASS socket/UDP/connect/execveat/io_uring and four synthetic exec denials")
