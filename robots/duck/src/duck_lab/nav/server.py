"""The duck's navigator API, for Mission Control (RFC-0014 §3.7, O22): navcore.server with the duck's own (RFC-0038 step 6c).

    python -m duck_lab.nav.server --robot GATE.sock --depth T.sock --map M.sock [--camera C.sock] --listen API.sock \
        --data DIR --out DIR

The server, its methods and its goal runs are navcore.server's (its docstring is the API); this module gives them what is the duck's:
its name, its run log (`duck/<scene>/mc<id>-...`, `robot: duck`), its navigator built on its profile (the variant, the version a runner
chose, the simulator's depth impairment and learned local controller), the robot-side guardrails with mapd's `lost` reasons, the
odometry scale of that profile, mapd's map and its calibration procedures (duck_lab.nav.calibration), and the command line. The names the
duck's tests and tools import from here are re-exported until step 8. `Navigator`, `RunLog` and `GoalRun` are looked up in this module at
each use, so a test that patches them here reaches the server."""

import argparse
from pathlib import Path

from duck_lab.nav import calibration, controller_args
from duck_lab.nav.calibration import Calibration
from duck_lab.nav.guardrails import RobotSide
from duck_lab.nav.kit import DUCK_KIT
from duck_lab.nav.run import Navigator
from duck_lab.nav.runlog import RunLog
from duck_lab.profile import load as load_profile
from navcore import server as core
from navcore.client import Rpc
from navcore.server import Handler, Server, SeededMap, UnixServer, bad_start_pose, interior_point, seed_map      # noqa: F401
from runfile.navcontract import ENDS, GOAL_KINDS      # noqa: F401

NAME, VERSION = "duck-nav-server", "0.2.0"


class GoalRun(core.GoalRun):
    """One goal on the duck: its Observatory run, its navigator, its thread."""

    def new_runlog(self, name: str, out: Path, goal_run: dict):
        srv = self.server
        return RunLog(srv.data, self.spec.get("scene") or srv.scene, name, "goal-run", out, goal_run={**goal_run, "robot": "duck"})

    def new_navigator(self, out: Path):
        srv = self.server
        return Navigator(sockets=srv.links,
                         log=out / "ticks.jsonl", runlog=self.runlog,
                         client=srv.client, calibration=srv.variant, profile_path=srv.profile,
                         depth_impairment=srv.depth_impairment, local_controller=srv.local_controller)

    def new_robot_side(self, guardrails: list, enforce, cfg):
        return RobotSide(guardrails, enforce, cfg)


class NavServer(core.NavServer):
    name, version = NAME, VERSION

    def __init__(self, sockets: dict, data: Path, out: Path, scene: str = "apartment", client: str = "duck-nav-server",
                 variant: str | None = "sim", profile: Path | None = None, depth_impairment: int | None = None,
                 local_controller: dict | None = None):
        super().__init__(sockets, data, out, scene, client)
        self.variant, self.profile = variant, profile       # the profile version every goal's navigator runs (phase 5 step 1)
        if depth_impairment is not None and variant != "sim":
            raise ValueError(f"--depth-impairment is the simulator's: the {variant or 'real'!r} duck's depth frames are not impaired")
        self.depth_impairment = {"enabled": True, "seed": depth_impairment} if depth_impairment is not None else None      # every goal's navigator's setting
        if local_controller and variant != "sim":
            raise ValueError(f"--local-controller learned is the simulator's for now: the {variant or 'real'!r} duck refuses it (RFC-0025 R8)")
        self.local_controller = local_controller      # every goal's navigator's local controller override (RFC-0025 section 3.7)

    def new_run(self, spec: dict) -> GoalRun:
        return GoalRun(self, spec)

    def base_scale(self) -> float:
        return float(load_profile(self.variant, self.profile).localisation.odometry.scale)

    def range_sensing(self):
        return DUCK_KIT.load_plugins(load_profile(self.variant, self.profile))["range_sensing"]

    def map_grid(self) -> dict:
        rpc = Rpc(Path(self.links["map"]))         # its own connection: the goal's mapd connection is its navigator's alone
        try:
            return rpc.call("map.grid", {"res_m": 0.05})
        finally:
            rpc.close()

    def calibration_procedures(self) -> list:
        return calibration.procedures(self)

    def calibration_params(self, procedure: str, given: dict) -> dict:
        return calibration.check_params(self, procedure, given)

    def new_calibration(self, procedure: str, params: dict):
        return Calibration(self, procedure, params)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k, what in (("robot", "the robot's socket: a gate's"), ("depth", "the depth sensor's socket"), ("map", "mapd's socket")):
        ap.add_argument(f"--{k}", type=Path, required=True, help=what)
    ap.add_argument("--camera", type=Path, help="the camera's socket (the host's, RFC-0021 step 6); none: no goal that looks for objects")
    ap.add_argument("--listen", required=True, help="a unix socket's path, or host:port (loopback: the API has no login)")
    ap.add_argument("--client", default="duck-nav-server", help="the name the navigator takes the lease under")
    ap.add_argument("--data", type=Path, required=True, help="where each goal run's own run is written (its runner copies it on)")
    ap.add_argument("--out", type=Path, default=Path("state/nav"), help="the navigator's own output folders, one per goal run")
    ap.add_argument("--scene", default="apartment", help="the Observatory scene of the runs")
    ap.add_argument("--variant", default="sim", help="the robot profile's variant (sim, or real)")
    ap.add_argument("--profile", type=Path, help="the profile version to run (its runner's choice, phase 5 step 1); default the robot's own")
    ap.add_argument("--depth-impairment", type=int, metavar="SEED", help="the simulated depth sensor's impairments on, with this seed (the simulator only)")
    controller_args.add_args(ap)
    args = ap.parse_args()
    sockets = {"robot": args.robot, "depth": args.depth, "map": args.map, **({"camera": args.camera} if args.camera else {})}
    nav = NavServer(sockets, args.data, args.out, args.scene, args.client, None if args.variant == "real" else args.variant,
                    args.profile, args.depth_impairment, controller_args.setting(args, ap))
    core.serve(nav, args.listen)


if __name__ == "__main__":
    main()
