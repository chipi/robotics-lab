"""lego-connect: the connector in front of one LEGO gate (RFC-0038 section 3.4).

    lego-connect --gate 127.0.0.1:8001 --socket /run/lab/nxt-robot.sock --robot-file robots.nxt-registered/nxt-1.json \
        --profile robots/nxt-shooterbot/profile.json --odom-sprocket-diameter-m 0.038 --odom-track-width-m 0.16

The navigator's `sockets.robot` is then the --socket path."""

import argparse
import signal
import sys
import threading
from pathlib import Path

from . import connector, settings

GIVEN = ("full_speed_mps", "full_turn_rps", "sprocket_diameter_m", "track_width_m", "left", "right", "invert_left", "invert_right")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="lego-connect", description=__doc__.splitlines()[0])
    ap.add_argument("--gate", required=True, help="the LEGO gate's JSON-RPC socket, host:port (nxt-web's --gate-port)")
    ap.add_argument("--socket", required=True, type=Path, help="the Unix socket that is the navigator's robot socket")
    ap.add_argument("--depth-socket", type=Path, help="a second Unix socket, the navigator's sockets.depth: range.stream, the gate's range as frames")
    ap.add_argument("--robot-file", type=Path, help="Mission Control's robot file: its adapter block's full_speed_mps, full_turn_rps, geometry")
    ap.add_argument("--profile", type=Path, help="the robot's profile: locomotion.cruise_mps and yaw_max_rad_s, where the robot file names none")
    ap.add_argument("--full-speed-mps", type=float)
    ap.add_argument("--full-turn-rps", type=float)
    ap.add_argument("--odom-sprocket-diameter-m", type=float, dest="sprocket_diameter_m")
    ap.add_argument("--odom-track-width-m", type=float, dest="track_width_m", help="the EFFECTIVE track width for turning (ADR-0013)")
    ap.add_argument("--left")
    ap.add_argument("--right")
    ap.add_argument("--invert-left", action="store_true", default=None)
    ap.add_argument("--invert-right", action="store_true", default=None)
    ap.add_argument("--poll-hz", type=float, default=connector.POLL_HZ)
    args = ap.parse_args(argv)
    host, _, port = args.gate.rpartition(":")
    if not host or not port.isdigit():
        ap.error(f"--gate is host:port, not {args.gate!r}")
    given = {k: v for k, v in vars(args).items() if k in GIVEN and v is not None}
    try:
        robot = settings.load(args.robot_file, args.profile, **given)
    except settings.SettingsError as exc:
        print(f"lego-connect: {exc}", file=sys.stderr)
        return 2
    server, hub = connector.serve(args.socket, (host, int(port)), robot, args.poll_hz)
    ranged = connector.serve_range(args.depth_socket, hub) if args.depth_socket else None
    print(f"lego-connect: {args.socket}{f' and {args.depth_socket}' if ranged else ''} -> {args.gate}", flush=True)
    done = threading.Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: done.set())
    done.wait()
    if ranged:
        ranged.shutdown()
        ranged.server_close()
        args.depth_socket.unlink(missing_ok=True)
    server.shutdown()
    server.server_close()
    hub.close()
    args.socket.unlink(missing_ok=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
