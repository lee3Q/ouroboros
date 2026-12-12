"""Real command with a same-group child and an out-of-band acknowledgement pipe."""

import os
import signal
import socket
import sys

high = "TOTAL 1 0 100%"
total = "| **TOTAL** | **4** | **3** | **25%** |"
low = (
    "| Name | Stmts | Miss | Cover |\n| --- | ---: | ---: | ---: |\n| low.py | 4 | 3 | 25% |\n"
    + total
)
sales = "| Item | Sales | Cost | Margin |\n| --- | ---: | ---: | ---: |\n"
reports = {
    "mixed": [high, low],
    "high": [high],
    "low": ["TOTAL 4 3 25%"],
    "integer": [high, sales + "| A | 4 | 3 | 25% |\n" + total],
    "decimal": [high, sales + "| A | 4.00 | 3.00 | 25% |\n" + total],
}

with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as control:
    control.connect(sys.argv[1])
    reader, writer = os.pipe()
    child = os.fork()
    if not child:
        control.close()
        os.close(writer)
        if not os.read(reader, 1):
            signal.pause()
        os._exit(0)
    os.close(reader)
    try:
        for row in [*reports[sys.argv[2]], "before-exit"]:
            print(row, flush=True)
            with open("signals", "a", encoding="utf-8") as signals:
                print(row.splitlines()[-1], file=signals)
            control.sendall(f"{os.getpid()} {child} {row.splitlines()[-1]}".encode())
            if control.recv(1) != b"+":
                sys.exit(2)
    finally:
        os.write(writer, b"+")
        os.close(writer)
        os.waitpid(child, 0)
