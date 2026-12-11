"""The EV3's gate on a simulated brick (LEGO-V1 step 2, RFC-0037; ADR-0040 decisions 8 and 10), for the workstation only.

The brick's program (ev3_gate.py, loaded from beside this file) runs unchanged on ev3_sim_mujoco.MujocoHardware: the lease, the 0.6 s deadman
and the 15 cm stop are the brick's own. What only a simulator has, the world's truth, is not on the gate's port: this program serves it on
a port of its own over HTTP, as nxt-web serves the NXT's, so a navigator that holds the gate cannot read it and the referee counts the
connections to it (ADR-0022):

| request | answers |
| --- | --- |
| `GET /api/sim/truth` | `{wall_ns, pose: [x, y, yaw]}`, the chassis pose from the world; the shape of nxt-web's |
| `GET /api/sim/geometry` | `{sprocket_diameter_m, track_width_m}`, what the model's tachos imply (measured on first use, a few seconds) |

Both are read-only and need no lease. Run it under nxt-web's interpreter (MuJoCo and nxt_lab are in its venv): it prints
`ev3-sim truth on HOST:PORT` and then the gate's own `ev3-gate listening on HOST:PORT`, each with the port it got (0 picks a free one).
"""

import argparse
import importlib.util
import json
import math
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent


def load_gate(path=None):
    """The brick's program, loaded by path: the program is a script for another machine and is not installed anywhere."""
    path = Path(path) if path else HERE / "ev3_gate.py"
    spec = importlib.util.spec_from_file_location("ev3_gate", str(path))
    module = importlib.util.module_from_spec(spec)
    sys.modules["ev3_gate"] = module
    spec.loader.exec_module(module)
    return module


def truth_server(hardware, host, port):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            reads = {"/api/sim/truth": hardware.sim_truth, "/api/sim/geometry": hardware.sim_geometry}
            read = reads.get(self.path.split("?", 1)[0])
            body = json.dumps(read() if read else {"error": "not found"}).encode()
            self.send_response(200 if read else 404)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer((host, port), Handler)
    server.daemon_threads = True
    return server


def main(argv=None):
    ap = argparse.ArgumentParser(description="The EV3's gate program on a MuJoCo brick, and the world's truth on a port of its own")
    ap.add_argument("--model", required=True, metavar="ROBOT_XML", help="the robot's MuJoCo model, e.g. robots/ev3-base/robot.xml")
    ap.add_argument("--world", metavar="SCENE_JSON", help="the scene's boxes and bounds (default: a bare floor)")
    ap.add_argument("--start", nargs=3, type=float, metavar=("X", "Y", "YAW_DEG"), default=(0.0, 0.0, 0.0), help="the start pose, metres and degrees")
    ap.add_argument("--host", default="127.0.0.1", help="the address both ports listen on (no authentication)")
    ap.add_argument("--port", type=int, default=8001, help="the gate's port")
    ap.add_argument("--truth-port", type=int, required=True, help="the truth's HTTP port")
    ap.add_argument("--takeover", action="append", default=[], metavar="NAME", help="a client name that may take the lease over (repeatable)")
    args = ap.parse_args(argv)
    gate = load_gate()
    import ev3_sim_mujoco       # nxt-web's venv: MuJoCo and nxt_lab

    hardware = ev3_sim_mujoco.MujocoHardware(args.model, args.world, (args.start[0], args.start[1], math.radians(args.start[2])))
    server = truth_server(hardware, args.host, args.truth_port)
    threading.Thread(target=server.serve_forever, name="truth", daemon=True).start()
    sys.stdout.write("ev3-sim truth on {}:{}\n".format(args.host, server.server_address[1]))
    sys.stdout.flush()
    gate.serve(hardware, args.host, args.port, args.takeover, " (MuJoCo simulation)")


if __name__ == "__main__":
    main()
