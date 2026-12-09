"""The navigator API for a robot whose navigation is all the core's (RFC-0038 step 10, ADR-0035: one navigator for every robot): the NXT's
and the EV3's, whose plugin set is `navcore.plugins` and whose profile names it. No robot package is installed for them: this module is
what their registration's `navigator_api` runs, behind `lab-nav-server`.

    python -m navcore.generic --robot CONNECTOR.sock --depth RANGE.sock --listen API.sock --data DIR --out DIR --profile FILE [--variant sim]

The server, its methods and its goal runs are navcore.server's. What a robot gives them here is read from its profile and nothing else: the
robot's name (the profile's `id`: the first part of its runs' keys), the run's robot record (that name and the footprint), the plugin set
(`plugins.load`), the joints, the odometry scale (`localisation.odometry.scale`, else 1). The run it writes declares the navigator's own four signals, the
robot's `move_limited_by`, the joints its profile names (`joints.names`: those its state carries an angle for, in the order of its `joints` list; none for
a profile that names none) and no IMU or body (a robot whose state carries none, and nothing here checks that against its state), and its sensor's
frames are `range_frame` records (a 1-D range sensor: `navcore.runlog.RANGE_FRAME`). The robot has no recovery to attempt
(`MAX_ATTEMPTS` 0: none is measured for it, and the numbers of a recovery are a robot's), no calibration procedure and no map service.

A profile that names a plugin the core does not have is refused at the first goal, naming it (`navcore.plugins.load`); such a robot gives its
own package and its own command, as the duck does."""

import argparse
import dataclasses
import types
from pathlib import Path

from navcore import plugins, recovery, runlog
from navcore import server as core
from navcore.interfaces import RobotKit
from navcore.navigator import Navigator
from runfile.profile import load_profile
from runfile.profilestore import describe, resolve

NAME, VERSION = "navcore-nav-server", "0.1.0"

NO_RECOVERY = types.SimpleNamespace(MAX_ATTEMPTS=0, CREEP_M=0.0, CREEP_FLOOR_MM=0.0, ARC_CLEAR_MM=0.0, START_MARGIN_M=0.0, pose_refusal=recovery.pose_refusal)

KIT = RobotKit(load_plugins=lambda profile: plugins.load(profile),
               local_controller=lambda profile, setting, tick_s: plugins.local_controller(profile, setting, tick_s),
               joints=(), recovery=NO_RECOVERY)


class CoreNavigator(Navigator):
    kit = KIT


def kit(profile) -> RobotKit:
    """The core's kit with the joints this profile names."""
    return dataclasses.replace(KIT, joints=tuple(profile.get("joints.names", ())))


def load(variant: str | None, path):
    """The profile at `path` (a file, or a store folder: its current version, read now) in the environment `variant`, with `meta` saying which
    file and what its checksum is: the checksum the runner's evaluator takes of the same file, which it compares with the navigator's."""
    file = resolve(Path(path))
    profile = load_profile(file, variant or "real")
    profile.meta = {**describe(file), "source": "given"}
    return profile


class GoalRun(core.GoalRun):
    def new_runlog(self, name: str, out: Path, goal_run: dict):
        srv = self.server
        profile = srv.profile()
        robot = profile.get("id")
        return runlog.RunLog(srv.data, runlog.robot_record(robot, profile), self.spec.get("scene") or srv.scene, name, "goal-run",
                             runlog.declared_signals(kit(profile).joints, imu=False, body_state=False), {"program": srv.name, "version": srv.version}, out_dir=out,
                             goal_run={**goal_run, "robot": robot}, frame_kind=runlog.RANGE_FRAME)

    def new_navigator(self, out: Path):
        srv = self.server
        return type("CoreNavigator", (CoreNavigator,), {"kit": kit(srv.profile())})(
            srv.links, srv.profile, log=out / "ticks.jsonl", runlog=self.runlog, client=srv.client, depth_impairment=srv.depth_impairment)


class NavServer(core.NavServer):
    name, version = NAME, VERSION

    def __init__(self, sockets: dict, data: Path, out: Path, scene: str = "apartment", client: str = "nav-server", variant: str | None = "sim",
                 profile: Path | None = None, depth_impairment: int | None = None):
        super().__init__(sockets, data, out, scene, client)
        if profile is None:
            raise ValueError("the profile of the robot this navigator runs: the core knows no robot's own")
        if depth_impairment is not None and variant != "sim":
            raise ValueError(f"--depth-impairment is the simulator's: the {variant or 'real'!r} robot's range frames are not impaired")
        self.variant, self.path = variant, profile
        self.depth_impairment = {"enabled": True, "seed": depth_impairment} if depth_impairment is not None else None

    def profile(self):
        """The profile this server hands its goals, read again at each use (a version chosen since applies from the next goal)."""
        return load(self.variant, self.path)

    def new_run(self, spec: dict) -> GoalRun:
        return GoalRun(self, spec)

    def base_scale(self) -> float:
        return float(self.profile().get("localisation.odometry.scale", 1.0))

    def range_sensing(self):
        return KIT.load_plugins(self.profile())["range_sensing"]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for k, what in (("robot", "the robot's socket: a connector's or a gate's"), ("depth", "the range sensor's socket")):
        ap.add_argument(f"--{k}", type=Path, required=True, help=what)
    ap.add_argument("--listen", required=True, help="a unix socket's path, or host:port (loopback: the API has no login)")
    ap.add_argument("--client", default="nav-server", help="the name the navigator takes the lease under")
    ap.add_argument("--data", type=Path, required=True, help="where each goal run's own run is written (its runner copies it on)")
    ap.add_argument("--out", type=Path, default=Path("state/nav"), help="the navigator's own output folders, one per goal run")
    ap.add_argument("--scene", default="apartment", help="the scene the runs are filed under")
    ap.add_argument("--variant", default="sim", help="the robot profile's variant (sim, or real)")
    ap.add_argument("--profile", type=Path, required=True, help="the profile version to run (its runner's choice): a file, or a store folder")
    ap.add_argument("--depth-impairment", type=int, metavar="SEED", help="the simulated range sensor's impairments on, with this seed (the simulator only)")
    args = ap.parse_args()
    nav = NavServer({"robot": args.robot, "depth": args.depth}, args.data, args.out, args.scene, args.client, args.variant, args.profile,
                    args.depth_impairment)
    core.serve(nav, args.listen)


if __name__ == "__main__":
    main()
