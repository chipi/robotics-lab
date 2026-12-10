"""The duck's navigator as a payload (RFC-0021 §3): navcore.payload with the duck's own (RFC-0038 step 6c).

    duck-payload --robot R.sock --depth T.sock --map M.sock [--camera C.sock] --listen P.sock --out DIR --data DATA --scene S --name N

The payload, its methods and its goal kinds are navcore.payload's (its docstring is the contract); this module gives them what is the
duck's: its name, its run log, its navigator built on its profile (the variant, the version a runner chose, the simulator's depth
impairment and learned local controller), the folder of its sites, and the command line. The names the duck's tests and tools import from
here are re-exported until step 8. `Navigator` and `RunLog` are looked up in this module at each use, so a test that patches them here
reaches the payload."""

import argparse
from pathlib import Path

from duck_lab.nav import controller_args
from duck_lab.nav.run import Navigator
from duck_lab.nav.runlog import RunLog
from duck_lab.robot import SITES
from navcore import payload as core
from navcore.goals import NAV_FIXES, nav_fixes
from navcore.payload import KINDS, Handler, Server      # noqa: F401

NAME, VERSION = "duck-lab", "0.2.0"


class Payload(core.Payload):
    name, version = NAME, VERSION

    def __init__(self, sockets: dict, out: Path, data: Path, scene: str, name: str, variant: str | None,
                 camera: Path | None = None, sites: Path = SITES, faults: dict | None = None, client: str | None = None,
                 profile: Path | None = None, depth_impairment: int | None = None, local_controller: dict | None = None):
        """`faults`: the navigator's test switches, set before it localises (duck-explore's --no-fix-gate, --no-frames,
        --fix-fault, --frame-fault). `depth_impairment`: a seed that turns the simulated depth sensor's impairments on for this run.
        `local_controller`: {"name": "learned", "model": path} (RFC-0025 section 3.7), the simulator only."""
        if local_controller and variant != "sim":
            raise ValueError(f"--local-controller learned is the simulator's for now: the {variant or 'real'!r} duck refuses it (RFC-0025 R8)")
        self.variant, self.client, self.profile = variant, client, profile
        self.depth_impairment = {"enabled": True, "seed": depth_impairment} if depth_impairment is not None else None
        self.local_controller = local_controller
        super().__init__(sockets, out, data, scene, name, camera=camera, sites=sites, faults=faults)

    def new_runlog(self, data: Path, scene: str, name: str):
        return RunLog(data, scene, name, "challenge", self.out)

    def new_navigator(self, sockets: dict):
        return Navigator(sockets, log=self.out / "ticks.jsonl", runlog=self.runlog, calibration=self.variant, client=self.client,
                         profile_path=self.profile, depth_impairment=self.depth_impairment, local_controller=self.local_controller)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    for k in ("robot", "depth", "map"):
        ap.add_argument(f"--{k}", type=Path, required=True, help=f"the robot's {k} socket")
    ap.add_argument("--listen", type=Path, required=True, help="the socket the runner calls")
    ap.add_argument("--out", type=Path, required=True, help="the navigator's own files (ticks.jsonl, the explorer's map)")
    ap.add_argument("--data", type=Path, required=True, help="where its own run is written (not the Observatory's data folder)")
    ap.add_argument("--scene", required=True)
    ap.add_argument("--name", required=True)
    ap.add_argument("--variant", default="sim", help="the robot profile's variant (sim, or real)")
    ap.add_argument("--profile", type=Path, help="the profile version to run (its runner's choice, phase 5 step 1); default the robot's own")
    ap.add_argument("--client", help="the name to speak to a gate as, when --robot is a gate's socket")
    ap.add_argument("--camera", type=Path, help="the camera's socket (a recogniser: the host's, RFC-0021 step 6); none: no objects")
    ap.add_argument("--sites", type=Path, default=SITES, help=f"the sites' folder (default {SITES})")
    ap.add_argument("--depth-impairment", type=int, metavar="SEED", help="the simulated depth sensor's impairments on, with this seed (the simulator only)")
    controller_args.add_args(ap)
    ap.add_argument("--recover-refusals", action="store_true",
                    help="a goal leg refused at its pose (no room to turn, start boxed in) recovers there and tries again, up to three "
                         "times (Navigator.recover_refusals); off, it ends at its first refusal")
    ap.add_argument("--nav-fix", type=nav_fixes, default=frozenset(), metavar="NAME[,NAME]",
                    help=f"the navigator's fixes under test (Navigator.nav_fixes), of {', '.join(NAV_FIXES)}; none by default")
    ap.add_argument("--no-fix-gate", action="store_true", help="every mapd fix is taken (a test)")
    ap.add_argument("--no-frames", action="store_true", help="the grid stays in mapd's frame (a test)")
    ap.add_argument("--fix-fault", help="T,DX,DY: from T s on, mapd's pose is shifted by (DX, DY) m (a test)")
    ap.add_argument("--frame-fault", help="T,DX,DY: as --fix-fault, and mapd's grid shifts with its pose (a test)")
    a = ap.parse_args()
    if a.fix_fault and a.frame_fault:
        ap.error("--fix-fault and --frame-fault are one fault: give one")
    if a.depth_impairment is not None and a.variant == "real":
        ap.error("--depth-impairment is the simulator's: the real duck's depth frames are not impaired")
    fault = a.fix_fault or a.frame_fault
    faults = {"no_fix_gate": a.no_fix_gate, "no_frames": a.no_frames, "fault_grid": bool(a.frame_fault),
              "fault": [float(v) for v in fault.split(",")] if fault else None}
    payload = Payload({"robot": a.robot, "depth": a.depth, "map": a.map}, a.out, a.data, a.scene, a.name,
                      None if a.variant == "real" else a.variant, camera=a.camera, sites=a.sites, faults=faults, client=a.client,
                      profile=a.profile, depth_impairment=a.depth_impairment, local_controller=controller_args.setting(a, ap))
    payload.nav.recover_refusals = a.recover_refusals
    payload.nav.nav_fixes = a.nav_fix
    core.serve(payload, a.listen, "duck-payload")


if __name__ == "__main__":
    main()
