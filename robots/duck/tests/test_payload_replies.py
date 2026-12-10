"""The payload's socket answers JSON-RPC by the lab's one table (runfile.jsonrpc, RFC-0033 §3): an unknown method is -32601, an error
inside a method -32603, each with the request's id, and a line that is not JSON is answered (-32700), not dropped (a client waiting
for its answer would wait for ever). The real Payload.call and Handler over a unix socket; the payload itself is a stand-in.
Run: cd robots/duck && uv run python tests/test_payload_replies.py"""

import json
import socket
import socketserver
import sys
import tempfile
import threading
from pathlib import Path

from duck_lab import payload
from navcore import payload as core_payload

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


class Stand:
    METHODS = {"goal.status": "_status"}
    stopped = threading.Event()

    def _status(self, _p):
        return {}["state"]

    def call(self, method, p):
        return payload.Payload.call(self, method, p)


sock = Path(tempfile.mkdtemp(prefix="payload-replies-")) / "payload.sock"
srv = socketserver.ThreadingUnixStreamServer(str(sock), core_payload.Handler)
srv.daemon_threads = True
srv.payload = Stand()
threading.Thread(target=srv.serve_forever, daemon=True).start()


def send(line: bytes):
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(3.0)
        s.connect(str(sock))
        s.sendall(line + b"\n")
        try:
            return json.loads(s.makefile("r").readline() or "null")
        except (TimeoutError, socket.timeout):
            return "no answer in 3 s"


unknown = send(json.dumps({"jsonrpc": "2.0", "id": 4, "method": "goal.frobnicate"}).encode())
check("must fail: an unknown method is -32601 with the request's id", isinstance(unknown, dict) and unknown.get("id") == 4
      and unknown["error"]["code"] == -32601, unknown)
inside = send(json.dumps({"jsonrpc": "2.0", "id": 5, "method": "goal.status"}).encode())
check("must fail: a KeyError inside a method is -32603 with the request's id, never 'no method'", isinstance(inside, dict)
      and inside.get("id") == 5 and inside["error"]["code"] == -32603 and "no method" not in inside["error"]["message"], inside)
bad = send(b"{not json")
check("must fail: a line that is not JSON is answered -32700, not dropped", isinstance(bad, dict) and bad["error"]["code"] == -32700, bad)
srv.shutdown()
print("PAYLOAD REPLIES", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
