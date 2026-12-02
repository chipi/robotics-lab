"""The lab's one JSON-RPC client (runfile/jsonrpc.py, RFC-0033 question 4) against a real Unix socket server: a reply found by its own
id among other lines, an error as RpcError (or what `errors` makes of it), hello and its check, a connection closed under a call,
and a subscription's latest notification.
Run: cd libs/runfile && uv run python tests/test_jsonrpc_client.py"""

import json
import socketserver
import tempfile
import threading
import time
from pathlib import Path

from helpers import Checks
from runfile import jsonrpc

check = Checks("JSON-RPC client")


class Server:
    """A socket server on a thread: `script(request, send)` runs for each request line; `send(obj)` writes one line."""

    def __init__(self, script):
        self.seen = []
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self):
                def send(obj):
                    self.wfile.write(((obj if isinstance(obj, str) else json.dumps(obj)) + "\n").encode())
                    self.wfile.flush()

                for line in self.rfile:
                    req = json.loads(line)
                    outer.seen.append(req)
                    if script(req, send) == "close":
                        return

        self.path = Path(tempfile.mkdtemp(prefix="jsonrpc-client-")) / "s.sock"
        self.srv = socketserver.ThreadingUnixStreamServer(str(self.path), Handler)
        self.srv.daemon_threads = True
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def stop(self):
        self.srv.shutdown()
        self.srv.server_close()


def script(req, send):
    method = req["method"]
    if method == "echo":
        send({"jsonrpc": "2.0", "method": "note", "params": {"n": 1}})
        send({"jsonrpc": "2.0", "id": req["id"] + 100, "result": "someone else's"})
        send(jsonrpc.result(req["id"], req.get("params")))
    elif method == "none":
        send({"jsonrpc": "2.0", "id": req["id"]})
    elif method == "fail":
        send(jsonrpc.error(req["id"], jsonrpc.REFUSED, "held by the app", {"gate": "held", "holder": "app"}))
    elif method == "plain":
        send({"jsonrpc": "2.0", "id": req["id"], "error": {"code": -32603, "message": "boom"}})
    elif method == "hello":
        send(jsonrpc.result(req["id"], {"protocol": req["params"].get("protocol", 1)}))
    elif method == "hang_up":
        return "close"


srv = Server(script)
c = jsonrpc.Client(srv.path)
check("a reply is the one with the request's own id, the notification and the other id skipped",
      c.call("echo", {"a": 1}) == {"a": 1} and c.call("echo", {"a": 2}) == {"a": 2})
check("a request without params carries none", "params" not in (c.call("echo") or {"x": 0}) and "params" not in srv.seen[-1], srv.seen[-1])
check("a reply without a result is an empty object", c.call("none") == {})
try:
    c.call("fail", {"x": 1})
    raised = None
except jsonrpc.RpcError as exc:
    raised = exc
check("an error reply is an RpcError with its method, code, message and data",
      raised is not None and (raised.method, raised.code, raised.message, raised.data)
      == ("fail", jsonrpc.REFUSED, "held by the app", {"gate": "held", "holder": "app"}), raised and vars(raised))
check("... and its str is `method: <the error object>`, as callers have always seen it",
      str(raised) == "fail: {'code': -32000, 'message': 'held by the app', 'data': {'gate': 'held', 'holder': 'app'}}", str(raised))
check("an RpcError is a RuntimeError (what callers catch)", isinstance(raised, RuntimeError))
try:
    c.call("plain")
except jsonrpc.RpcError as exc:
    plain = exc
check("an error without data has data {}", plain.data == {} and plain.code == -32603 and plain.message == "boom", vars(plain))
c.close()


class Mine(Exception):
    pass


calls = []


def errors(method, err):
    calls.append((method, err))
    return Mine(f"{method}: mine") if (err.get("data") or {}).get("gate") == "held" else None


c = jsonrpc.Client(srv.path, errors=errors)
try:
    c.call("fail")
    raised = None
except Mine as exc:
    raised = exc
check("`errors` is asked first and what it returns is raised", isinstance(raised, Mine) and str(raised) == "fail: mine"
      and calls[0][0] == "fail" and calls[0][1]["code"] == jsonrpc.REFUSED, calls)
try:
    c.call("plain")
    raised = None
except jsonrpc.RpcError as exc:
    raised = exc
check("... and when it gives None the error is an RpcError", raised is not None and raised.message == "boom", raised)
c.close()

seen_before = len(srv.seen)
checked = []
c = jsonrpc.Client(srv.path, hello={"client": "me", "protocol": 7}, check_hello=checked.append)
check("hello is the first call, with the params given, and its result goes to check_hello",
      srv.seen[seen_before]["method"] == "hello" and srv.seen[seen_before]["params"] == {"client": "me", "protocol": 7}
      and checked == [{"protocol": 7}], (srv.seen[seen_before:], checked))
check("... and the client works after it", c.call("echo", {"b": 1}) == {"b": 1})
c.close()
seen_before = len(srv.seen)
c = jsonrpc.Client(srv.path)
check("no hello given, none sent", srv.seen[seen_before:] == [], srv.seen[seen_before:])
c.close()

made = []
orig_close = jsonrpc.Client.close


def spying_close(self):
    made.append(self)
    orig_close(self)


jsonrpc.Client.close = spying_close


def refuse(reply):
    raise ValueError(f"not this one: {reply}")


try:
    jsonrpc.Client(srv.path, hello={"client": "me"}, check_hello=refuse)
    raised = None
except ValueError as exc:
    raised = exc
jsonrpc.Client.close = orig_close
check("a hello its check refuses is re-raised and the socket closed", isinstance(raised, ValueError) and len(made) == 1
      and made[0]._sock._closed, (raised, len(made)))

c = jsonrpc.Client(srv.path)
try:
    c.call("hang_up")
    raised = None
except Exception as exc:    # noqa: BLE001
    raised = exc
check("must fail: a connection closed under a call is a ConnectionError naming the method, not a JSON decode error",
      isinstance(raised, ConnectionError) and "hang_up" in str(raised), (type(raised).__name__, str(raised)))
c.close()
srv.stop()


def feed(req, send):
    if req["method"] == "hello":
        send(jsonrpc.result(req["id"], {}))
    if req["method"] == "sub.quiet":
        send(jsonrpc.result(req["id"], {"subscribed": True}))
        send({"jsonrpc": "2.0", "method": "state", "params": {"n": 1}})
    if req["method"] == "sub.garbage":
        send("this is not json")
    if req["method"] in ("sub", "sub.bare"):
        send(jsonrpc.result(req["id"], {"subscribed": True}))
        send({"jsonrpc": "2.0", "method": "other", "params": {"skip": True}})
        for n in (1, 2, 3):
            send({"jsonrpc": "2.0", "method": "state", "params": {"n": n}})


def wait_for(cond, s=3.0):
    end = time.monotonic() + s
    while not cond() and time.monotonic() < end:
        time.sleep(0.01)
    return cond()


srv = Server(feed)
got = []
s = jsonrpc.Stream(srv.path, "sub", {"hz": 5}, "state", got.append, hello={"client": "me"})
wait_for(lambda: len(got) == 3)
check("a stream's latest is the params of the last notification of its method, on_message called for each, others skipped",
      s.latest == {"n": 3} and got == [{"n": 1}, {"n": 2}, {"n": 3}], (s.latest, got))
check("... hello first (id 0), then the subscription (id 1) with its params",
      [(r["id"], r["method"], r.get("params")) for r in srv.seen[:2]] == [(0, "hello", {"client": "me"}), (1, "sub", {"hz": 5})], srv.seen)
s.close()
s2 = jsonrpc.Stream(srv.path, "sub.bare", None, "state")
wait_for(lambda: s2.latest is not None)
check("params None sends none and no hello is sent unasked; on_message is optional",
      s2.latest is not None and "params" not in srv.seen[-1] and srv.seen[-1]["method"] == "sub.bare", srv.seen[-1])
s2.close()
# closing a stream is quiet: its thread ends without a traceback, whether the line was busy or had been silent past the read timeout;
# an error that was not a close is kept in `.error` and still raised on the thread, as before
crashes = []
real_hook, threading.excepthook = threading.excepthook, crashes.append


def streams_threads(before):
    return [t for t in threading.enumerate() if t not in before]


for idle in (0.0, 0.5):
    before = set(threading.enumerate())
    q = jsonrpc.Stream(srv.path, "sub.quiet", None, "state", timeout=0.2)
    wait_for(lambda: q.latest is not None)
    time.sleep(idle)
    q.close()
    ours = streams_threads(before)
    for t in ours:
        t.join(2.0)
    check(f"a stream closed after {idle} s of silence: its thread ends, no traceback, no error", q.latest == {"n": 1}
          and not any(t.is_alive() for t in ours) and crashes == [] and q.error is None, (crashes, [t.name for t in ours if t.is_alive()], q.error))
g = jsonrpc.Stream(srv.path, "sub.garbage", None, "state", timeout=0.2)
wait_for(lambda: g.error is not None and crashes)
check("a stream that fails on its own (a line that is not JSON) keeps the error in .error and still raises it on its thread",
      isinstance(g.error, ValueError) and len(crashes) == 1 and crashes[0].exc_value is g.error, (g.error, crashes))
threading.excepthook = real_hook
g.close()
srv.stop()

check.done()
