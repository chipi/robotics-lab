"""The keys every robot's profile carries for the navigator (RFC-0038 step 6d part i, D14): what the planner, the follower and the stall and
rest rules need from any robot, a capability or not. The core reads them itself; the keys a capability owns (a drop's rings, the head's look, a map
service's fix) are the plugin's and are not here. A robot that has not measured one carries an assumed number, marked `measured: "assumed"` with a
`why` in its block (the LEGO profiles'); a profile that lacks one is refused by `check`, naming it.

Not keys of the profile: the stall rule's own numbers (`navcore.goals.PROGRESS_M`, `NO_PROGRESS_S`: a leg whose path has not got 0.10 m shorter in
15 s ends as stalled), which RFC-0038 step 5 left in the core as the navigator's policy."""

# the footprint's circle and its two planning rings; the follower's reach and tolerance; the slowest speed and turn rate the recovery walks by; the
# squeeze that slows a turn and the stuck watch; the pace; the rest after a leg; the planner's cell
CELL = "localisation.grid_res_m"
UNIVERSAL = (
    "footprint.radius_m", "footprint.lethal_m", "footprint.inflate_m",
    "locomotion.slowest_mps", "locomotion.yaw_max_rad_s", "locomotion.lookahead_m", "locomotion.lookahead_near_m", "locomotion.goal_tol_m",
    "locomotion.slow_clearance_m",
    "locomotion.stuck.window_s", "locomotion.stuck.moved_max_m",
    "locomotion.pace.caution_mps", "locomotion.pace.look_m", "locomotion.pace.unknown_reach_m",
    "locomotion.rest.window_s", "locomotion.rest.still_m", "locomotion.rest.still_deg", "locomotion.rest.max_s",
    CELL,
)


class MissingUniversalKey(LookupError):
    """A profile lacks keys every robot's carries; the message names each."""


def missing(profile) -> list:
    """The UNIVERSAL paths the profile has no number at."""
    out = []
    for path in UNIVERSAL:
        v = profile.get(path)
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            out.append(path)
    return out


def check(profile) -> None:
    """MissingUniversalKey, naming every missing key and the robot, unless the profile has them all."""
    gone = missing(profile)
    if gone:
        raise MissingUniversalKey(
            f"the profile of {profile.get('id', '?')} has no number at {', '.join(gone)}: the navigator reads these in every robot's profile "
            f"(RFC-0038 D14); a robot that has not measured one carries an assumed number, marked `measured: \"assumed\"` with a `why`")
