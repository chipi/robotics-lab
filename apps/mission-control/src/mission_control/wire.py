"""The wire to a gate and the client of the navigator API: the two pieces every adapter that talks to a process shares (ADR-0040 decision 10).

`Wire` is one connection to a gate (RFC-0017): hello with its protocol checked, requests answered by id, the gate's `gate.lease_lost` notifications.
It is a Unix socket here; the LEGO gate's (lego.py) is TCP and overrides `_open`. `NavigatorClient` is the navigator API of RFC-0014 section 3.7 over TCP
to lab-nav-server, for goal runs: goal.start, goal.status, goal.cancel. Any robot with a navigator is given it, the duck's and the LEGO robots' alike."""

import json
import re
import socket
import threading
import time
from pathlib import Path

from robotgate import GateError, ProtocolError, check_protocol
from runfile.navcontract import ContractError, ENDS, check_calibration_state, check_hello, check_state, speaks

CALL_TIMEOUT_S = 5.0
POLL_EVERY_S = 0.2
# what the navigator server says when its own link to the robot or mapd fails around a simulator reset (a JSON-RPC internal error naming the exception)
NAVIGATOR_LINK_ERRORS = ("ConnectionRefusedError", "ConnectionResetError", "BrokenPipeError", "ConnectionAbortedError", "TimeoutError")
FAILS_BEFORE_LOST = 15    # polls in a row that fail before the navigator is called gone (3 s)


class Wire:
    """One connection to the gate: hello, requests with answers, and the gate's `gate.lease_lost` notifications."""

    def __init__(self, path: Path, client: str, notify=None):
        self.client, self.notify = client, notify
        self.hello: dict = {}
        self.sock = self._open(path)
        self._rfile = self.sock.makefile("r")
        self._lock = threading.Lock()
        self._pending: dict = {}
        self._id = 0
        self.alive = True
        threading.Thread(target=self._read, daemon=True).start()
        try:
            self.hello = self.call("hello", {"client": client})        # the gate's own answer (its protocol), kept for the facts
            check_protocol(self.hello)
        except ProtocolError:
            self.alive = False
            self.sock.close()
            raise

    @staticmethod
    def _open(path) -> socket.socket:
        """The connected socket to the gate: a Unix socket here; the LEGO gate's (lego.py) is TCP and overrides this."""
        sock = socket.socket(socket.AF_UNIX)
        sock.settimeout(CALL_TIMEOUT_S)
        try:
            sock.connect(str(path))
        except OSError as exc:      # the reason an offline robot shows: which gate, and what the system said (no socket file, refused)
            sock.close()
            raise ConnectionError(f"the gate does not answer at {path}: {exc}") from None
        sock.settimeout(None)
        return sock

    def _read(self) -> None:
        try:
            for line in self._rfile:
                msg = json.loads(line)
                mid = msg.get("id")
                if mid in self._pending:
                    event, box = self._pending[mid]
                    box.update(msg)
                    event.set()
                elif mid is None:
                    self._note(msg.get("method", ""), msg.get("params") or {})
        except (OSError, ValueError):
            pass
        finally:
            self.alive = False
            for event, box in list(self._pending.values()):
                box.setdefault("error", {"code": -32000, "message": "the connection to the gate closed", "data": {"gate": "upstream"}})
                event.set()

    def call(self, method: str, params: dict | None = None):
        if not self.alive:
            raise ConnectionError("the connection to the gate is closed")
        event, box = threading.Event(), {}
        with self._lock:
            self._id += 1
            mid = self._id
            self._pending[mid] = (event, box)
            req = {"jsonrpc": "2.0", "id": mid, "method": method}
            if params:
                req["params"] = params
            try:
                self.sock.sendall((json.dumps(req) + "\n").encode())
            except OSError as exc:
                self._pending.pop(mid, None)
                raise ConnectionError(f"the gate did not take {method}: {exc}") from None
        if not event.wait(CALL_TIMEOUT_S):
            self._pending.pop(mid, None)
            raise TimeoutError(f"no answer to {method} from the gate in {CALL_TIMEOUT_S:g} s")
        self._pending.pop(mid, None)
        err = box.get("error")
        if err:
            data = dict(err.get("data") or {})
            code = data.pop("gate", None)
            if code == "upstream":
                raise ConnectionError(err.get("message", "robotd does not answer"))
            if code:
                raise GateError(code, err.get("message", code), **data)
            raise RuntimeError(f"{method}: {err}")
        return box.get("result", {})

    def _note(self, method: str, params: dict) -> None:
        if method.startswith("gate.") and self.notify:
            self.notify(method[len("gate."):], params)

    def close(self) -> None:
        self.alive = False
        try:
            self.sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        self.sock.close()


class NavigatorClient:
    """The navigator API of RFC-0014 §3.7 for goal runs: the same interface as the fake's navigator, over TCP to
    lab-nav-server. `step()` polls the server's status (decisions and objects since the last poll) and hands them to the
    callbacks; `goal_status()` is what the last poll saw."""

    def __init__(self, address: str, clock=time.monotonic):
        host, _, port = address.rpartition(":")
        self.address = (host or "127.0.0.1", int(port))
        self.clock = clock
        self._on_decision = lambda text, **data: None
        self._on_objects = lambda objs: None
        self._active = False
        self._senses: bool | None = None
        self._hello_contract: str | None = None      # what the last calibration_list's hello named
        self._status: dict = {"state": "idle"}
        self._dn, self._ov, self._fails, self._last = 0, -1, 0, -1e9
        self.on_start = None        # called with goal.start's answer when a goal has started (the adapter reads its profile then)
        self.on_anomaly = None      # called with each anomaly the navigator raises (contract 1.1's goal.status `anomalies`)
        self._an = 0

    def bind(self, on_decision, on_objects) -> None:
        self._on_decision, self._on_objects = on_decision, on_objects

    def _rpc(self, method: str, params: dict | None = None, timeout: float = CALL_TIMEOUT_S):
        with socket.create_connection(self.address, timeout=timeout) as sock:
            sock.sendall((json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}) + "\n").encode())
            line = sock.makefile("r").readline()
        if not line:        # closed with no answer: the link, not a malformed one
            raise ConnectionError(f"the navigator server closed the connection with no answer to {method}")
        reply = json.loads(line)
        if "error" in reply:
            message = reply["error"].get("message", str(reply["error"]))
            # the navigator's own link to the robot failed: link trouble one hop further. Named anywhere in the message: lab-nav-server
            # says its client's RpcError whole ("RpcError: map: {... 'message': 'ConnectionRefusedError: ...'}")
            if re.search(r"\b(" + "|".join(NAVIGATOR_LINK_ERRORS) + r"):", message):
                raise ConnectionError(message)
            raise RuntimeError(message)
        return reply["result"]

    def _cancel_quietly(self, reason: str) -> None:
        """A goal.cancel that may find nothing to cancel or no one to hear it: tried once, briefly, and its failure is not another."""
        try:
            self._rpc("goal.cancel", {"reason": reason}, 2.0)
        except (OSError, RuntimeError, ValueError):
            pass

    def senses(self) -> bool | None:
        """Does the robot's range sensing report drops (`hello`'s `senses.drops`, contract 1.11)? None when the navigator does not say or does
        not answer. An answer is kept: what a robot senses is its plugin set's, which a restart does not change."""
        if self._senses is None:
            try:
                reply = check_hello(self._rpc("hello", timeout=2.0)).get("senses")
            except (OSError, RuntimeError, ValueError, ContractError):
                return None
            self._senses = bool(reply.get("drops")) if isinstance(reply, dict) and "drops" in reply else None
        return self._senses

    def scene_map(self) -> dict:
        """The simulator's scene as the runner would hand it to a goal as its map (`scene.map`, libs/runner/CONTRACT.md), an occupancy grid."""
        return self._rpc("scene.map")

    def goal_start(self, spec: dict) -> dict:
        self._dn, self._ov, self._fails, self._an = 0, -1, 0, 0
        try:
            hello = check_hello(self._rpc("hello"))     # asked at every goal: the server behind the address can be restarted between two
            if spec.get("start_pose") and not speaks(hello, "1.5"):
                # a navigator below 1.5 would ignore the field and run the goal in the wrong frame: worse than no run
                self._status = {"state": "refused", "reason": f"the navigator speaks contract {hello.get('contract')}: it takes no start pose (1.5)"}
                return {"run_key": None}
            if (spec.get("map") or spec.get("map_mode")) and not speaks(hello, "1.10"):
                # one below 1.10 ignores a map and would plan on none: a run on the wrong map, not a refusal
                self._status = {"state": "refused", "reason": f"the navigator speaks contract {hello.get('contract')}: it takes no map (1.10)"}
                return {"run_key": None}
        except ContractError as exc:
            self._status = {"state": "refused", "reason": str(exc)}
            return {"run_key": None}
        except (OSError, RuntimeError, ValueError) as exc:      # nothing that starts a goal has been sent yet
            self._status = {"state": "refused", "reason": f"the navigator server did not answer: {exc}"}
            return {"run_key": None}
        try:
            out = self._rpc("goal.start", spec)
        except (OSError, ValueError) as exc:
            # sent, and no answer (timeout, a reset, a closed connection): the navigator may have taken the goal and be running it untracked,
            # so it is told to stop and the run is failed, not refused: a refusal says the goal did not start
            self._cancel_quietly("Mission Control did not hear goal.start's answer")
            self._status = {"state": "failed", "reason": f"the navigator server did not answer goal.start, so the goal may have started: it was told to cancel ({exc})"}
            return {"run_key": None}
        except RuntimeError as exc:                             # it answered, with an error: the goal did not start
            self._status = {"state": "refused", "reason": f"the navigator server did not answer: {exc}"}
            return {"run_key": None}
        if "error" in out:
            err = out["error"]
            self._status = {"state": "refused", "reason": err.get("message", str(err))}
            return {"run_key": None}
        if spec.get("start_pose") and not out.get("placed"):
            self._cancel_quietly("the navigator did not place the robot")
            self._status = {"state": "refused", "reason": "the navigator answered no `placed` to the start pose: it was not heard, so the goal is cancelled"}
            return {"run_key": None}
        self._active = True
        self._status = {"state": "running", "run_key": out["run_key"]}
        if self.on_start:
            note = self.on_start(out)
            if note:
                self._on_decision(note, rule="profile", values=out.get("profile") or {})
        return {"run_key": out["run_key"]}

    def goal_status(self) -> dict:
        return dict(self._status)

    def goal_cancel(self) -> None:
        try:
            self._rpc("goal.cancel")
        except (OSError, RuntimeError, ValueError) as exc:     # not delivered: said, never a cancel that looks done while the goal runs on
            raise ConnectionError(f"the navigator server did not take the cancel: {exc}") from None
        # taken, and no wait for the run's end: the navigator ends it at its next tick and `step` sees it; the caller's answer must not depend on that

    # --- calibration (contract 1.3): the navigator drives, its runner adds the truth's reference, Mission Control keeps the meaning ---

    def calibration_list(self) -> list:
        """The procedures the navigator drives: none from one that speaks less than 1.3, which has no such methods."""
        hello = check_hello(self._rpc("hello"))
        self._hello_contract = hello.get("contract")
        if not speaks(hello, "1.3"):
            return []
        return self._rpc("calibration.list")["procedures"]

    def calibration_why_none(self) -> str:
        """Why the last `calibration_list` was empty, from the contract the navigator's hello named then: below 1.3 it has no such methods;
        from 1.3 it answers, and an empty list is its robot's (the NXT's core has no procedure to drive)."""
        c = self._hello_contract
        if c is not None and not speaks({"contract": c}, "1.3"):
            return f"this navigator speaks contract {c}, and calibration came with 1.3"
        return f"this navigator (contract {c}) lists no calibration procedure for this robot"

    def calibration_start(self, procedure: str, params: dict) -> dict:
        return self._rpc("calibration.start", {"procedure": procedure, "params": params})

    def calibration_status(self) -> dict:
        st = self._rpc("calibration.status")
        check_calibration_state(st.get("state"))
        return st

    def calibration_cancel(self) -> None:
        self._rpc("calibration.cancel")

    def settle(self, seconds: float) -> None:
        """Poll until the run has ended or `seconds` are up: a STOP or a cancel is seen by the navigator at its next tick."""
        end = time.monotonic() + seconds
        while self._active and time.monotonic() < end:
            self._poll()
            if not self._active:
                return
            time.sleep(0.1)

    def step(self) -> None:
        if self._active and self.clock() - self._last >= POLL_EVERY_S:
            self._last = self.clock()
            self._poll()

    def _poll(self) -> None:
        try:
            st = self._rpc("goal.status", {"decisions_since": self._dn, "objects_since": self._ov, "anomalies_since": self._an})
            self._fails = 0
        except (OSError, RuntimeError, ValueError) as exc:
            self._fails += 1
            if self._fails >= FAILS_BEFORE_LOST:
                self._active = False
                self._status = {"state": "interrupted", "reason": f"the navigator server stopped answering: {exc}"}
            return
        for d in st.get("decisions", []):
            self._on_decision(d["text"], rule=d.get("rule"), values=d.get("values") or {}, n=d["n"])
        self._dn = st.get("decisions_n", self._dn)
        for a in st.get("anomalies") or []:     # a 1.0 navigator answers none: none raised
            if self.on_anomaly:
                self.on_anomaly(a)
        self._an = st.get("anomalies_n", self._an)
        if st.get("objects") is not None:
            self._on_objects(st["objects"])
            self._ov = st["objects_v"]      # after they were applied: a failure leaves it behind, and the server sends them again
        self._status = {k: st.get(k) for k in ("state", "reason", "progress", "result", "broken", "run_key")}
        try:
            check_state(st.get("state"))
        except ContractError as exc:            # the navigator's failure, said: a run never waits on a state it cannot end
            self._status.update(state="failed", reason=str(exc))
        if self._status["state"] in ENDS:
            self._active = False
