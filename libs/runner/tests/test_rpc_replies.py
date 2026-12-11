"""The runner's socket servers answer JSON-RPC by one table (runfile.jsonrpc, RFC-0033 §3): the navigator API in front of Mission
Control (outpost_runner.navapi) replies to a failed call with the request's id, so the runner's own client (outpost_runner.rpc, which waits
for its id) gets the error at once instead of waiting for its timeout.
Run: cd libs/runner && uv run python tests/test_rpc_replies.py"""

import socketserver
import sys
import tempfile
import threading
import time
from pathlib import Path

from outpost_runner import navapi
from outpost_runner.rpc import Rpc

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


class Stub:
    def call(self, method, params):
        if method == "goal.status":
            return {"state": "idle"}
        raise RuntimeError(f"{method}: the navigator said no")


sock = Path(tempfile.mkdtemp(prefix="rpc-replies-")) / "api.sock"
srv = socketserver.ThreadingUnixStreamServer(str(sock), navapi.Handler)
srv.daemon_threads = True
srv.runner = Stub()
threading.Thread(target=srv.serve_forever, daemon=True).start()

rpc = Rpc(str(sock), timeout=10.0)
check("a result is answered", rpc.call("goal.status") == {"state": "idle"})
t0 = time.monotonic()
try:
    rpc.call("goal.start", {})
    raised = None
except Exception as exc:        # noqa: BLE001
    raised = exc
took = time.monotonic() - t0
check("must fail: a failed call reaches the runner's client as its error, at once (not after the 10 s timeout)",
      isinstance(raised, RuntimeError) and "the navigator said no" in str(raised) and took < 2.0, (type(raised).__name__, str(raised)[:120], round(took, 2)))
rpc.close()
srv.shutdown()
print("RPC REPLIES", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
