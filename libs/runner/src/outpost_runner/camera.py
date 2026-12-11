"""The simulated camera as a sensor the host serves (RFC-0021 step 6): the runner's side, not the navigator's. It reads the
truth itself (the host kind's reader, outpost_host.truth_reader: the pose is all it takes) and answers on a socket with what the
camera recognises, so the navigator gets what a real camera's detector would give it and never the truth (outpost_runner.sim_camera has the sensor model).

    server = CameraServer(host, path).start()     # ...; server.stop()

Newline JSON-RPC 2.0 on a unix socket (the robot's sockets' framing, navcore.client.Rpc):
  hello         -> {name, version, contract}    contract: runfile.navcontract.CAMERA_CONTRACT
  camera.info   -> {hfov_deg, range_m, period_s}
  camera.detect -> {wall_ns, detections: [{kind, x, y, radius, z0, z1, range_m, confidence, source}]}   relative to the duck
The navigator's side is navcore.camera.CameraClient."""

from __future__ import annotations

import json
import socket
import socketserver
import threading
import time
from dataclasses import asdict
from pathlib import Path

from outpost_runner.sim_camera import SimCamera
from outpost_runner import robots
from runfile import jsonrpc
from runfile.navcontract import CAMERA_CONTRACT
import outpost_host


class CameraServer:
    def __init__(self, host, path: Path, variant: str = "sim", seed: int | None = None, camera: SimCamera | None = None):
        if not outpost_host.has_truth(host):
            raise ValueError(f"{host.source}: this host has no truth: no simulated camera")
        self.path = Path(path)
        self.camera = camera or SimCamera(config=robots.profile(variant).get("sensors.camera", {}), seed=seed)
        self.host = host
        self._body = None
        self._lock = threading.Lock()        # one truth read, and the camera's random draws, at a time
        self._server = None
        self.looks = 0

    def call(self, method: str, p: dict):
        if method == "hello":
            return {"name": "sim-camera", "version": 1, "contract": CAMERA_CONTRACT}
        if method == "camera.info":
            return {k: self.camera.cfg[k] for k in ("hfov_deg", "range_m", "period_s")}
        if method == "camera.detect":
            with self._lock:
                pose = self._truth()
                found = self.camera.detect(pose)
                self.looks += 1
            return {"wall_ns": time.time_ns(), "detections": [asdict(d) for d in found]}
        raise jsonrpc.UnknownMethod(method)

    def _truth(self) -> tuple:
        """The robot's true pose; the truth's reader connected again once when it went away (a reset restarts the duck's body server)."""
        for attempt in (1, 2):
            try:
                if self._body is None:
                    self._body = outpost_host.truth_reader(self.host)
                return self._body.read()[0]
            except (OSError, ValueError):
                if self._body is not None:
                    try:
                        self._body.close()
                    except OSError:
                        pass
                self._body = None
                if attempt == 2:
                    raise
        raise AssertionError("unreachable")

    def start(self) -> "CameraServer":
        if self.path.exists():
            probe = socket.socket(socket.AF_UNIX)
            try:
                probe.connect(str(self.path))
                in_use = True
            except OSError:
                in_use = False         # a file left by a runner that ended: no one answers on it
            finally:
                probe.close()
            if in_use:
                raise RuntimeError(f"{self.path}: a camera is already served there (another runner on this host): "
                                   f"one runner per simulator")
        self._body = outpost_host.truth_reader(self.host)
        self.path.unlink(missing_ok=True)
        server = self

        class Handler(socketserver.StreamRequestHandler):
            def handle(self) -> None:
                for line in self.rfile:
                    out = jsonrpc.answer(line, server.call)
                    try:
                        self.wfile.write((json.dumps(out) + "\n").encode())
                        self.wfile.flush()
                    except OSError:
                        return

        class Server(socketserver.ThreadingUnixStreamServer):
            daemon_threads = True

        self._server = Server(str(self.path), Handler)
        threading.Thread(target=self._server.serve_forever, name="camera-server", daemon=True).start()
        return self

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._body is not None:
            try:
                self._body.close()
            except OSError:
                pass
            self._body = None
        self.path.unlink(missing_ok=True)

    def __enter__(self):
        return self.start()

    def __exit__(self, *exc):
        self.stop()
