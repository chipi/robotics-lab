"""Shared by the EV3 gate's tests: check/finish, the program under test, a subprocess of it on a free loopback port with --fake, and a
wire to it. The program is found on PYTHONPATH first (a mutant copy of it, tests/run_mutants.py), else beside tests/."""

import json
import socket
import subprocess
import sys
from pathlib import Path

sys.path.append(str(Path(__file__).resolve().parents[1]))
import ev3_gate  # noqa: E402

PROGRAM = ev3_gate.__file__
SIM_PROGRAM = str(Path(PROGRAM).with_name("ev3_sim.py"))      # the workstation wrapper: found beside the program under test, a mutant copy or the real one
failures: list = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:200]}]" if detail else ""))
    if not cond:
        failures.append(name)


def finish(label: str) -> None:
    if failures:
        print(f"FAIL {label}: {len(failures)} failed: {failures}")
        sys.exit(1)
    print(f"PASS {label}")


class Brick:
    """The program with --fake, on a port it picked itself (--port 0), stopped with SIGTERM (as on the brick)."""

    def __init__(self, *args):
        self.proc = subprocess.Popen([sys.executable, PROGRAM, "--fake", "--port", "0", "--takeover", "operator-laptop", *args],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        line = self.proc.stdout.readline()
        if "listening on" not in line:
            raise RuntimeError(f"the program did not start: {line!r}")
        self.port = int(line.split("listening on ")[1].split()[0].rsplit(":", 1)[1])

    def wire(self, client=None):
        return Wire(self.port, client)

    def stop(self):
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        self.proc.stdout.close()


class Wire:
    def __init__(self, port: int, client=None):
        self.sock = socket.create_connection(("127.0.0.1", port), timeout=5)
        self.rfile = self.sock.makefile("r")
        self.n = 0
        if client:
            self.call("hello", {"client": client})

    def raw(self, line: str) -> dict:
        self.sock.sendall(line.encode() + b"\n")
        return json.loads(self.rfile.readline())

    def send(self, method, params=None) -> dict:
        self.n += 1
        req = {"jsonrpc": "2.0", "id": self.n, "method": method}
        if params:
            req["params"] = params
        reply = self.raw(json.dumps(req))
        assert reply["id"] == self.n, reply
        return reply

    def call(self, method, params=None):
        """The result; an error reply comes back as ('error', the error object)."""
        reply = self.send(method, params)
        return reply["result"] if "result" in reply else ("error", reply["error"])

    def close(self):
        self.rfile.close()
        self.sock.close()
