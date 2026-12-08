"""What the navigator is given of the duck's own (RFC-0038 step 6b): its plugin loader, its local controller, its joints, its recovery numbers
and what it adds to the calibration event (the range sensor's mount, under `tof`). The core's `Navigator` reads them from the `kit` its robot's subclass sets (navcore.interfaces.RobotKit).

The callables go through the modules at each call, so a test that replaces `plugins.load` or sets a number in `nav.recovery` is heard."""

from duck_lab import plugins
from duck_lab.joints import JOINTS
from duck_lab.nav import recovery
from navcore.interfaces import RobotKit


def tof_cal(profile) -> dict:
    """The depth sensor as mounted (the profile's sensors.tof8x8.mount): what the `calibration` event records for a replay."""
    mount = profile.sensors.tof8x8.mount
    return {"pitch_offset_deg": float(mount.pitch_offset_deg), "range_kind": mount.range_kind}


def calibration(profile) -> dict:
    """What the duck adds to the `calibration` event: the depth sensor's mount under `tof` (the key duck-replay reads)."""
    return {"tof": tof_cal(profile)}


DUCK_KIT = RobotKit(load_plugins=lambda profile: plugins.load(profile),
                    local_controller=lambda profile, setting, tick_s: plugins.local_controller(profile, setting, tick_s),
                    joints=JOINTS, recovery=recovery, calibration=calibration)
