"""A goal's guardrails (RFC-0014 §3.4.8): navcore.guardrails' keep-out, `Guard` and `RobotSide` (RFC-0038 step 6a), with the duck's part.

What stays here is the one thing that is the duck's: mapd's `lost` reasons (RFC-0002 §3.6) that are a guardrail. The core's
`RobotSide` takes them as an argument; this one gives them, so the server and the tests build it as before."""

from navcore import guardrails as core
from navcore.guardrails import (KEEPOUT_SPACING_M, NAVIGATOR, ROBOT_SIDE, SUPPORTED, WATCH_S, Guard, keepout_points,     # noqa: F401
                                _UNSEEN)

MAPD_BREAKS = {"bumped": "contact", "carried": "contact", "fell": "fall"}      # mapd's `lost` reasons (RFC-0002 §3.6) that are a guardrail


class RobotSide(core.RobotSide):
    __doc__ = core.RobotSide.__doc__

    def __init__(self, guardrails: list, enforce, cfg):
        super().__init__(guardrails, enforce, cfg, MAPD_BREAKS)
