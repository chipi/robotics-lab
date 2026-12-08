"""The body as a run keeps it: navcore.body's reading of robotd's state and health (RFC-0038 step 6a), with the duck's joints.

The reading, the watches and the declared signals moved to the core, which names no joint; what stays here is the one thing that
is the duck's: the joints a state's per-joint lists are read against when a caller gives none."""

from navcore import body as core
from navcore.body import (FLAGS, JOINT_LISTS, LIMITS, SIGNALS, BodyWatch, Held, StopWatch, _num, health_values,    # noqa: F401
                          health_verdict, joint_signals)


def state_values(s: dict, joints: tuple | None = None) -> dict:
    """One robot.state's body signals; the duck's joints (robotd's JOINT_NAMES order) unless the caller names others."""
    if joints is None:
        from duck_lab.joints import JOINTS as joints
    return core.state_values(s, joints)
