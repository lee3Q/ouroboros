import http.client, http.server, os, socket, subprocess, sys, threading

assert not any(k.endswith(("TOKEN", "API_KEY")) for k in os.environ)


def denied(f):
    try:
        f()
    except PermissionError:
        return
    raise AssertionError(f)


denied(lambda: subprocess.run(["/usr/bin/id"]))
for name in ("codex", "claude"):
    assert subprocess.run([name]).returncode == 126
denied(lambda: socket.socket(socket.AF_INET6))
denied(lambda: socket.socket(type=socket.SOCK_DGRAM))
if "CLOSED" in os.environ:
    denied(socket.socket)
else:
    denied(lambda: socket.socket().bind(("0.0.0.0", 0)))
    denied(lambda: socket.socket().connect(("192.0.2.1", 12345)))

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(204)
            self.end_headers()

    with http.server.HTTPServer(("127.0.0.1", 0), Handler) as server:
        threading.Thread(target=server.handle_request, daemon=True).start()
        c = http.client.HTTPConnection(*server.server_address, timeout=3)
        c.request("GET", "/")
        assert c.getresponse().status == 204
if not sys.argv[1:]:
    subprocess.run([sys.executable, __file__, "child"], check=True)
