"""The LEGO robots' navigator plugins (RFC-0038 step 9), shared by the NXT and the EV3: `diffdrive@1`, `range1d@1`,
`dead_reckoning@1`, `looking@none`. Each answers a navcore.interfaces Protocol; a robot's numbers are its profile's.

`PLUGINS` maps an ident to its class and `plugin_set(profile)` builds the four for a robot: the registry resolving them through the
robot's own package, by the profile's `plugins` block, is step 7's (those blocks still name the connector-less `nxt-tracks@1` and
`ev3-wheels@1`), and so is the local controller (`rules@1`).
"""

from .dead_reckoning import DeadReckoning
from .diffdrive import DiffDrive
from .looking import NoLooking
from .range1d import Range1d

PLUGINS = {cls.ident: cls for cls in (DiffDrive, Range1d, DeadReckoning, NoLooking)}
SET = {"locomotion": "diffdrive@1", "range_sensing": "range1d@1", "localisation": "dead_reckoning@1", "looking": "looking@none"}


def plugin_set(profile, **localisation) -> dict:
    """One instance of each interface's plugin for a robot with this profile; `localisation` is dead_reckoning's settings (extent,
    scene, res_m, fix)."""
    out = {interface: PLUGINS[ident](profile) for interface, ident in SET.items() if interface != "localisation"}
    out["localisation"] = PLUGINS[SET["localisation"]](profile, **localisation)
    return out
