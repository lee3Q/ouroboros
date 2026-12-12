"""Synthetic CLI. Invoked via an absolute Python shebang in a private directory."""

import fcntl
import json
import os
from pathlib import Path
import sys


def event(text):
    return json.dumps(
        {"type": "item.completed", "item": {"type": "agent_message", "text": text}},
        ensure_ascii=False,
    ).encode()


def main():
    assert sys.argv[1] == "exec"
    name = Path.cwd().name
    capacities = [fcntl.fcntl(fd, fcntl.F_GETPIPE_SZ) for fd in range(3)]
    Path("started").write_text(f"{os.getpid()} {capacities}")
    assert max(capacities) < 192 * 1024
    if name == "early":
        os.close(0)
        os.write(2, "early/끝".encode())
        raise SystemExit(29)
    with open("ack", "rb", buffering=0) as ack:
        # Both pipes must drain before the child is willing to consume stdin.
        for i in range(24):
            print(event(f"{name}/{i}/" + "x" * 8192).decode(), flush=True)
            print(f"{name}/{i}/" + "y" * 8192, file=sys.stderr, flush=True)
        Path("written").touch()
        prompt = b"prompt-" + name.encode()
        if name == "duplex":
            prompt += b"p" * 262144
        assert prompt in sys.stdin.buffer.read()
        os.write(1, event(name + "/ready") + b"\n")
        assert ack.read(1) == b"R"
        if name != "nonzero":
            os.write(2, "끝".encode())
            os.close(2)
        # One atomic write into a drained pipe. The callback must run before
        # the final two bytes of the code point can even be written.
        marker = event(name + "/result/🌱")
        packet = event(name + "/split") + b"\n" + marker[:-4]
        assert len(packet) < 4096 and os.write(1, packet) == len(packet)
        assert ack.read(1) == b"S"
        os.write(1, marker[-4:] + (b"\n" if name == "timeout" else b""))
        if name == "timeout":
            Path("blocked").touch()
            ack.read(1)
            raise AssertionError("unexpected release")
        os.close(1)
        if name == "nonzero":
            os.write(2, "끝".encode())
            raise SystemExit(23)


if __name__ == "__main__":
    main()
