#!/usr/bin/env python3
"""A stand-in for `timp` that costs nothing. It breaks answers in the ways that the real one can, and saves each request.

Put it first in PATH as `timp`, next to an empty program `nvattest`, with an own HOME that has a wallet file and
~/.timp/agent/config.json. Write a mode to $HOME/mode, send one message in the agent, and count the lines of $HOME/requests.
More than one request for a chat message can be more than one payment."""
import http.server
import json
import os
import socketserver
import sys
import time

HOME = os.path.expanduser("~")
ERRORS = {   # The codes and words of the real proxy.
    "busy": (429, "the provider is busy: all slots are used", "provider_busy"),
    "later": (429, "the provider is busy: try again", "provider_busy"),
    "pin": (502, "provider TLS key does not match the attested key", "tls_pin_mismatch"),
    "wrong": (400, "`messages`: only text content is supported", "unsupported_content"),
    "none": (404, "no healthy provider available for model m", "model_not_found"),
    "empty": (402, "insufficient USDC balance for 0x1: 0", "insufficient_balance"),
    "limit": (402, "daily limit of 1000000 micro-USDC reached: 990000 used in the last 24 hours", "insufficient_budget"),
    "crash": (500, "internal proxy error: division by zero", "internal_error"),
}


def chunk(delta, end=None):
    data = {"id": "1", "object": "chat.completion.chunk", "created": 1, "model": "m",
            "choices": [{"index": 0, "delta": delta, "finish_reason": end}]}
    return b"data: " + json.dumps(data).encode() + b"\n\n"


class Proxy(http.server.BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        self.send_error(404)

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        with open(f"{HOME}/requests", "ab") as file:
            file.write(body + b"\n")
        mode = open(f"{HOME}/mode").read().strip()   # good, early, start, middle, tool, error, unsigned, nothing, cap, or a key of ERRORS
        if mode == "early":                          # The connection breaks before the answer.
            return self.connection.shutdown(2)
        if mode in ERRORS:
            status, text, code = ERRORS[mode]
            out = json.dumps({"error": {"message": text, "type": code, "code": code}}).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            if mode in ("busy", "later"):            # As the real one: the others have no mark.
                self.send_header("x-should-retry", "true" if mode == "later" else "false")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            return self.wfile.write(out)
        self.send_response(200)                      # As the real one: no length, the end is the end of the connection.
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.end_headers()
        if mode in ("good", "middle", "error", "tool", "unsigned", "cap"):
            for word in "This is the first half of a long answer.".split():
                self.wfile.write(chunk({"content": word + " "}))
                time.sleep(0.02)
        if mode in ("tool", "cap"):                  # It breaks inside a tool call, or reaches the token cap there.
            self.wfile.write(chunk({"tool_calls": [{"index": 0, "id": "c1", "type": "function", "function": {"name": "read_file", "arguments": "{\"pa"}}]}))
        if mode == "unsigned":
            self.wfile.write(b'data: {"error": {"message": "do not use the text of job 0xab: the provider did not sign this answer (x)"}}\n\n')
        if mode == "error":
            self.wfile.write(b'data: {"error": {"message": "provider streaming inference failed for job 0xab: reset"}}\n\n')
        if mode == "cap":
            self.wfile.write(chunk({}, "length") + b"data: [DONE]\n\n")
        if mode in ("good", "nothing"):
            self.wfile.write(chunk({}, "stop") + b"data: [DONE]\n\n")


if __name__ == "__main__":
    if sys.argv[1:2] != ["up"]:
        sys.exit(print("0x" + "1" * 40))
    server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Proxy)   # HTTPServer looks up a host name first, for up to 35 s.
    server.daemon_threads = True
    print(f"export OPENAI_BASE_URL=http://127.0.0.1:{server.server_address[1]}/v1", flush=True)
    server.serve_forever()
