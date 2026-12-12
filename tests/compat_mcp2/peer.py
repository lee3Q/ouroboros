"""Synthetic stdin/stdout peer for ClaudeSDKClient. Never sends a prompt."""

import json
from pathlib import Path
import sys
import time


def send(**frame):
    print(json.dumps(frame), flush=True)


def read():
    return json.loads(input())


def request(key, method, params, number=None):
    message = {"jsonrpc": "2.0", "method": method, "params": params}
    if number is not None:
        message["id"] = number
    send(
        type="control_request",
        request_id=key,
        request={"subtype": "mcp_message", "server_name": "probe", "message": message},
    )


def receive(key):
    frame = read()
    assert frame["type"] == "control_response", frame
    response = frame["response"]
    assert response["request_id"] == key, response
    return response["response"]["mcp_response"]


def main():
    if "-v" in sys.argv:
        print("2.1.100")
        return
    init = read()
    assert init["request"]["subtype"] == "initialize"
    send(
        type="control_response",
        response={"subtype": "success", "request_id": init["request_id"], "response": {}},
    )
    request(
        "init",
        "initialize",
        {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "probe", "version": "1"},
        },
        1,
    )
    assert receive("init")["result"]["serverInfo"]
    request("ready", "notifications/initialized", {})
    receive("ready")
    request("list", "tools/list", {}, 2)
    assert receive("list")["result"]["tools"][0]["name"] == "echo"
    call = {"name": "echo", "arguments": {"value": "ok"}}
    request("echo", "tools/call", call, 3)
    assert receive("echo")["result"]["content"][0]["text"] == "echo:ok"
    request("wait", "tools/call", {"name": "echo", "arguments": {"value": "wait"}}, 4)
    while not Path.home().joinpath("entered").exists():
        time.sleep(0.01)
    request("cancel", "notifications/cancelled", {"requestId": 4})
    replies = {}
    for _ in range(2):
        response = read()["response"]
        replies[response["request_id"]] = response["response"]["mcp_response"]
    assert replies["wait"]["id"] == 4 and replies["wait"]["error"]["code"] in (-32800, 0), replies
    assert "cancel" in replies
    request("again", "tools/call", call, 5)
    assert receive("again")["result"]["content"][0]["text"] == "echo:ok"
    Path.home().joinpath("passed").write_text(str(replies["wait"]["error"]["code"]))
    assert sys.stdin.read() == ""
    Path.home().joinpath("eof").touch()


if __name__ == "__main__":
    main()
