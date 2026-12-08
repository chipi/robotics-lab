"""The LEGO robots' looking (RFC-0038 section 3.3, `looking@none`): they cannot look. `capable = False`, so the navigator leaves a spot
the sensor cannot see unseen, not blocked, and never asks for a look; `look_at` still answers as a robot that refuses one does."""


class NoLooking:
    name = "looking"
    version = 0                     # `looking@none`: the ident is the name; there is no version of nothing
    ident = "looking@none"
    capable = False
    along_m = continue_m = 0.0      # nothing is looked along: a cliff stop's edge is never looked at (this robot has no drop to stop at)
    survey_steps, survey_step_deg = 0, 0.0      # the explorer's survey turns none: it takes one survey where it stands

    def __init__(self, profile=None):
        # the objects' footprint keys, when the profile has them (a robot with a camera); none: the objects are refused
        self.overhead_clear_m = profile.get("footprint.overhead_clear_m") if profile is not None else None
        self.standoff_m = profile.get("footprint.standoff_m") if profile is not None else None
        self.robot = None

    def bind(self, robot) -> None:
        self.robot = robot

    def look_at(self, target: tuple, pose: tuple, hold, view, tick_s: float = 0.1) -> dict:
        return {"failed": "this robot cannot look"}

    def settled(self) -> bool:
        return True                 # nothing moves

    def restore(self, hold, view, tick_s: float = 0.1) -> None:
        pass
