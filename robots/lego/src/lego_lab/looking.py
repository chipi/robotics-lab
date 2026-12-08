"""The LEGO robots' looking (RFC-0038 section 3.3, `looking@none`): they cannot look. `capable = False`, so the navigator leaves a spot
the sensor cannot see unseen, not blocked, and never asks for a look; `look_at` still answers as a robot that refuses one does."""


class NoLooking:
    name = "looking"
    version = 0                     # `looking@none`: the ident is the name; there is no version of nothing
    ident = "looking@none"
    capable = False

    def __init__(self, profile=None):
        self.robot = None

    def bind(self, robot) -> None:
        self.robot = robot

    def look_at(self, target: tuple, pose: tuple, hold, view, tick_s: float = 0.1) -> dict:
        return {"failed": "this robot cannot look"}

    def settled(self) -> bool:
        return True                 # nothing moves

    def restore(self, hold, view, tick_s: float = 0.1) -> None:
        pass
