"""Run the selected Python tests with process-local network and CLI guards."""

import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory


def main():
    with TemporaryDirectory() as directory:
        root = Path(directory)
        for name in ("codex", "claude", "gemini", "openai", "litellm"):
            stub = root / name
            stub.write_text("#!/bin/sh\nexit 126\n")
            stub.chmod(0o700)
        os.environ.update(HOME=directory, PATH=directory, PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
        attempts = []

        def deny(event, args):
            if event == "socket.__new__" and args[1] == socket.AF_UNIX:
                return  # asyncio local socketpair
            if event in {
                "socket.__new__",
                "socket.connect",
                "socket.getaddrinfo",
                "socket.sendto",
                "subprocess.Popen",
                "os.system",
                "os.posix_spawn",
                "os.exec",
            }:
                attempts.append(event)
                raise PermissionError(event)

        sys.addaudithook(deny)
        import pytest

        result = pytest.main(
            [
                "-c",
                os.devnull,
                "--noconftest",
                "-p",
                "pytest_asyncio.plugin",
                "-q",
                *sys.argv[1:],
            ]
        )
        print("Blocked attempts:", attempts)
        return 1 if attempts else result


if __name__ == "__main__":
    sys.exit(main())
