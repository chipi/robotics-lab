"""The simulator's truth, read by the runner (RFC-0021 step 2): Pollen's body server (this host kind's truth reader,
§3.1) on the host's truth_port, sampled on a thread of its own. The payload never imports this.

    sampler = Sampler(host, on_sample=lambda s: ...)    # s: Sample(wall_ns, t, pose [x, y, yaw], z, quat, sim_time, joints)
    sampler.start(); ...; sampler.latest; sampler.stop()
    sampler.probe(); ...; sampler.on_sample = f; sampler.start()    # what the touches op's answer decides is built first, and nothing is missed

`t` is seconds since the sampler started (the runner's clock); `wall_ns` the host's wall clock, the one the navigator
stamps its rows with (`wall_ns`), so a sample pairs with a row by it. `sim_time` is the simulator's own time: the real-time
factor is how fast it moves against the wall clock (`rtf`)."""

from __future__ import annotations

import json
import math
import socket
import threading
import time
from dataclasses import dataclass

from outpost_host.host import Host

HZ = 20.0
# Below this real-time factor a run's timing, timeouts and the 0.1 s truth pairing are not what they say: the run is the anomaly
# `rtf_low` and has no verdict (RFC-0025 question 7). 0.95 is a guess; every run so far read 0.999 to 1.001.
RTF_LOW = 0.95
RTF_MIN_WALL_S = 5.0     # the factor is a ratio over the run so far: not evaluated before this much wall time (the first samples are noise)


@dataclass(frozen=True)
class Sample:
    wall_ns: int
    t: float
    pose: tuple          # x, y, yaw of the trunk in the world
    z: float             # the trunk's height
    quat: tuple          # the trunk's whole orientation, w, x, y, z
    sim_time: float | None
    joints: tuple | None = None     # the joint positions in the wire's order (the profile's joints.names): the whole body, so a
                                    # MuJoCo check of a recorded pose says whether the body touched (robots/duck/sim/contacts.py)
    touches: tuple | None = None    # the simulator's own touches since the sample before ({part, other, first_t, last_t, depth_m,
                                    # steps, and from the v2 patch first_pos, deep_pos}, its times sim_time's), every 5 ms physics step;
                                    # None: this body server has no touches op


class Body:
    """One connection to the body server at `address`, (host, port) (newline JSON: hello, then read)."""

    def __init__(self, address: tuple, timeout: float = 5.0):
        self._sock = socket.create_connection(address, timeout=timeout)
        self._f = self._sock.makefile("rw")
        self._lock = threading.Lock()        # one request and its reply at a time (a test's threads share one Body)
        self.height, self.quat, self.joints = None, None, None
        self._call({"op": "hello", "protocol": 1, "joints": 15})

    def _call(self, req: dict) -> dict:
        with self._lock:
            self._f.write(json.dumps(req) + "\n")
            self._f.flush()
            line = self._f.readline()
        if not line:
            raise ConnectionError("the body server closed the connection")
        return json.loads(line)

    def pose(self) -> tuple:
        """(x, y, yaw) now; `height` and `quat` kept beside it (what an evaluator, a probe or a test reads)."""
        pose, self.height, self.quat, _ = self.read()
        return pose

    def read(self) -> tuple:
        """(pose, z, quat, sim_time) now; the joint positions kept beside it (`joints`)."""
        r = self._call({"op": "read"})
        self.joints = tuple(r["positions"]) if "positions" in r else None
        w, x, y, z = r["imu"]["quat"]
        yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
        return (r["trunk"][0], r["trunk"][1], yaw), r["trunk"][2], (w, x, y, z), r.get("sim_time")

    def touches(self) -> list | None:
        """The simulator's touches since the last call, then forgotten by it; None from a body server without the op (Pollen's
        own: robotics-lab's patch adds it, robots/duck/sim/patches/body-server-touches.patch, scripts/host-setup)."""
        r = self._call({"op": "touches"})
        if "error" in r:
            if "unknown op" in r["error"]:
                return None
            raise RuntimeError(f"the body server's touches: {r['error']}")
        return r["touches"]

    def close(self) -> None:
        self._sock.close()


class Sampler:
    def __init__(self, host: Host, on_sample=None, hz: float = HZ):
        from outpost_host.kinds import has_truth     # kinds imports Body from here: read when a sampler is made, not at import

        if not has_truth(host):
            raise ValueError(f"{host.source}: this host has no truth")
        self.host, self.on_sample, self.period = host, on_sample, 1.0 / hz
        self.latest: Sample | None = None
        self.samples = 0
        self.touching = False         # set by probe (start does): the body server answers the touches op
        self.error = None
        self._first = None           # (wall_ns, sim_time) of the first sample: the real-time factor's base
        self._stop = threading.Event()
        self._thread = None
        self._t0 = None
        self._body = None

    def probe(self) -> "Sampler":
        """Connect and ask whether the body server has the touches op (`touching`), which the run's contact source and evaluator depend on, without
        sampling: a run builds them between probe and start, so `on_sample` is set before the first sample and none is missed."""
        from outpost_host.kinds import KINDS     # kinds imports Body from here: read when a sampler starts, not at import
        if self._body is None:
            self._body = KINDS[self.host.kind].truth(self.host)     # the kind's reader: the duck's Body, the NXT's HTTP read
            ask = getattr(self._body, "touches", None)
            self.touching = ask is not None and ask() is not None      # the first call also drops what touched before the run
        return self

    def start(self) -> "Sampler":
        self.probe()
        self._t0 = time.monotonic()
        self.sample()                # one at once: `latest` is set when start returns
        self._thread = threading.Thread(target=self._loop, name="truth-sampler", daemon=True)
        self._thread.start()
        return self

    def sample(self) -> Sample:
        pose, z, quat, sim_time = self._body.read()
        touches = tuple(self._body.touches()) if self.touching else None
        s = Sample(time.time_ns(), round(time.monotonic() - self._t0, 3), pose, z, quat, sim_time, getattr(self._body, "joints", None),
                   touches)
        if self._first is None:
            self._first = (s.wall_ns, sim_time)
        self.latest = s
        self.samples += 1
        if self.on_sample:
            self.on_sample(s)
        return s

    def _loop(self) -> None:
        nxt = time.monotonic()
        while not self._stop.is_set():
            nxt += self.period
            try:
                self.sample()
            except Exception as e:      # noqa: BLE001 - said once, and the sampler stops: an evaluator with no truth must know
                self.error = f"{type(e).__name__}: {e}"
                return
            self._stop.wait(max(0.0, nxt - time.monotonic()))

    def rtf(self) -> float | None:
        """The simulator's real-time factor since the first sample: simulated seconds per wall second."""
        if not self._first or self.latest is None or self._first[1] is None or self.latest.sim_time is None:
            return None
        wall = (self.latest.wall_ns - self._first[0]) / 1e9
        return round((self.latest.sim_time - self._first[1]) / wall, 3) if wall > 0 else None

    def clock(self) -> dict | None:
        """The simulator's time beside the wall clock since the first sample, as a run records it: {sim_s, wall_s, rtf}, or None when
        the host has no simulated time (the NXT's runs on the wall clock)."""
        r = self.rtf()
        if r is None:
            return None
        return {"sim_s": round(self.latest.sim_time - self._first[1], 3), "wall_s": round((self.latest.wall_ns - self._first[0]) / 1e9, 3),
                "rtf": r}

    def rtf_low(self, below: float = RTF_LOW) -> dict | None:
        """The clock when the factor is below `below` after RTF_MIN_WALL_S of wall time, else None."""
        c = self.clock()
        return c if c and c["wall_s"] >= RTF_MIN_WALL_S and c["rtf"] < below else None

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)
        try:
            if self._body is not None:
                self._body.close()
        except OSError:
            pass
