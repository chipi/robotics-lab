"""The duck's navigator: the loop of navcore.navigator with the duck's kit and its profile (RFC-0038 step 6b).

The loop, its constants and the goal rules moved to navcore (`navcore.navigator.Navigator`, `navcore.goals`); this module is what is the
duck's: `Navigator`, which gives the core the duck's plugin loader, joints, recovery numbers and the calibration event's `tof` (duck_lab.nav.kit) and
reads the duck's profile (robots/duck/profile.json, RFC-0020) in an environment, and the loaders of single numbers of that profile.
A test that patches `Rpc`, `StateStream`, `time` or `WATCHDOG_S` patches the module the loop runs in, navcore.navigator.
"""

from pathlib import Path

from duck_lab.nav.kit import DUCK_KIT
from duck_lab.nav.runlog import RunLog
from duck_lab.profile import load as load_profile
from navcore.navigator import Navigator as CoreNavigator


def host_links(host, robot: str = "robot") -> dict:
    """Navigator(**host_links(host), ...): a host's sockets (RFC-0021: `outpost_host.load()`), the robot's own or, with
    robot="gate", its gate's. Never the truth: that is the runner's (outpost_host.truth, RFC-0021 step 6)."""
    return {"sockets": {"robot": host.sockets[robot], "depth": host.sockets["depth"], "map": host.sockets["map"]}}


def load_scale(variant: str | None) -> float:
    """The robot's odometry scale in an environment (the profile's localisation.odometry.scale), 1.0 for the real duck (None)."""
    return float(load_profile(variant).localisation.odometry.scale)


def load_tof(variant: str | None) -> dict:
    """The robot's depth sensor as mounted in an environment (the profile's sensors.tof8x8.mount): {pitch_offset_deg, range_kind};
    mapd's (3 degrees, along the optical axis) for the real duck (None)."""
    mount = load_profile(variant).sensors.tof8x8.mount
    return {"pitch_offset_deg": float(mount.pitch_offset_deg), "range_kind": mount.range_kind}


def load_pivot_vx(variant: str | None) -> float:
    """The forward speed a turn on the spot is sent with in an environment (the profile's locomotion.pivot.vx_mps); 0 for the
    real duck (None). The simulator's pivot creeps forward, the real duck's backward by upstream (RFC-0008 §4)."""
    return float(load_profile(variant).locomotion.pivot.vx_mps)


class Navigator(CoreNavigator):
    """The duck's navigator: the loop above with the duck's kit and its profile, read from robots/duck/profile.json in an environment."""
    kit = DUCK_KIT

    def __init__(self, sockets: dict, log: Path | None = None,
                 calibration: str | None = "sim", runlog: RunLog | None = None, client: str | None = None, profile=None,
                 profile_path=None, depth_impairment: dict | None = None, local_controller: dict | None = None):
        # `calibration` names the environment ("sim", or None for the real duck); the profile is the duck's, in that environment
        # (robots/duck/profile.json), unless one is given; `profile_path`: the profile version its runner hands it (phase 5 step 1)
        super().__init__(sockets, lambda: profile if profile is not None else load_profile(calibration, profile_path), log=log,
                         runlog=runlog, client=client, depth_impairment=depth_impairment, local_controller=local_controller)
