"""A goal leg's own rules, the parts of the navigator that need no robot (RFC-0038 step 6b; they were in duck_lab.nav.run): the stall rule's
bookkeeping (`Progress`), the lethal ring a goal plans with (`goal_ring`, `goal_rings`, `plan_narrowing`) and the fixes under test
(`NAV_FIXES`, `nav_fixes`)."""

import argparse
import math

from navcore.grid import plan

# A leg whose planned path has not got PROGRESS_M shorter in NO_PROGRESS_S ends as "stalled": trial 6
# spent three 60 s timeouts following an unseen wall in search of a door that was not there. Path
# length, not straight-line distance, so a detour that first leads away is still progress.
PROGRESS_M = 0.10
NO_PROGRESS_S = 15.0
# The path is the one it planned on its own map, from where it believes it is: the true way can get shorter while it stalls.
STALLED_WHY = f"{NO_PROGRESS_S:.0f} s without getting closer, by its own map"

# The navigator's fixes under test, each off unless named (--nav-fix; docs/wip/LEARNING-ARC-FINDINGS.md, the navigator's failures):
# stuck-gap: a gap in the stuck watch's samples (a look, a glance) breaks its window (category E)
# detour: a new route longer than the best so far counts progress from its own length (category B)
# narrow: no way at the goal's lethal ring, a plan at the profile's footprint.narrow_lethal_m (a doorway the memory narrowed by a
# few cm; 0.10 for every plan passed v2's doors 14 of 16 against 7 of 16 and came within the footprint of 5 boxes in clutter
# against 1, 2026-12-02). Not with a goal's own clearance: that is the ring.
# stand-memory: what the depth sensor sees while the duck stands for a look (glance_at: a glance, a step-look) joins the obstacle memory,
# each frame placed with its own pose (ch3-s2's touched end of `box` was in view for two stands and never remembered)
# sweep-guard: each walking or arcing tick, before the command is sent, a disc of the profile's footprint.reach_m is swept round the trunk
# along the command for SWEEP_HORIZON_S against the remembered obstacle points (nav/sweep.py); one it closes on stops the duck and replans
# (ch24-s3 and ch24-s4 walked on into a post the memory held, the belief 0.1175 m of it or less)
NAV_FIXES = ("detour", "narrow", "stand-memory", "stuck-gap", "sweep-guard")


def goal_ring(fp, clearance_m=None) -> float:
    """The lethal ring a goal plans with: its own clearance (a mission's, the contract's conditions.clearance_m), else the
    profile's footprint.lethal_m. ValueError when the clearance is not above the footprint's radius or is above its inflate_m."""
    if clearance_m is None:
        return fp.lethal_m
    c = float(clearance_m)
    if not fp.radius_m < c <= fp.inflate_m:
        raise ValueError(f"clearance_m {c:g} is outside ({fp.radius_m:g}, {fp.inflate_m:g}]: above the footprint's radius, at most "
                         f"its inflate_m")
    return c


def goal_rings(fp, clearance_m, narrow: bool) -> tuple:
    """The rings a goal's plan tries, largest first: the goal's (goal_ring), then with the narrow fix on and no clearance of the
    goal's own, the profile's footprint.narrow_lethal_m when it has one below it."""
    ring = goal_ring(fp, clearance_m)
    fallback = getattr(fp, "narrow_lethal_m", None) if narrow and clearance_m is None else None
    return (ring, fallback) if fallback is not None and fallback < ring else (ring,)


def plan_narrowing(grid_at, start: tuple, goal: tuple, rings: tuple) -> tuple:
    """(way, grid, ring) at the first of `rings` (lethal_m, largest first) whose grid (grid_at(ring)) has a way; with none,
    (None, the first ring's grid, the first ring)."""
    first = None
    for ring in rings:
        grid = grid_at(ring)
        first = first or (grid, ring)
        way = plan(grid, start, goal)
        if way is not None:
            return way, grid, ring
    return None, first[0], first[1]


def nav_fixes(s: str) -> frozenset:
    """`--nav-fix` a,b: the named fixes, each one of NAV_FIXES."""
    names = frozenset(v.strip() for v in s.split(",") if v.strip())
    bad = sorted(names - set(NAV_FIXES))
    if bad or not names:
        raise argparse.ArgumentTypeError(f"--nav-fix takes one or more of {', '.join(NAV_FIXES)}, comma separated: {s!r}")
    return names


class Progress:
    """The stall rule's bookkeeping. `known` counts what the map remembers of drops: when it grows, the best path length so
    far was measured on a map without them and progress counts again from the path as it is (challenge 11 seed 5: a pit
    found ahead made the way 4.15 m against a 2.54 m best, and the leg stalled while walking round it)."""

    def __init__(self, start: float):
        self.best, self.at, self.known = math.inf, start, None

    def update(self, left: float, now: float, known: int, rerouted: bool = False) -> bool:
        """True: stalled. `rerouted`: a new route replaced the one followed; one longer than the best is a detour and counts
        from its own length (ch28-s6 R5 rules: the short way closed, the detour was walked, the leg stalled with 5.77 m left
        against a 1.83 m best)."""
        if (known != self.known and self.known is not None) or (rerouted and left > self.best + PROGRESS_M):
            self.best, self.at = left, now
        elif left < self.best - PROGRESS_M:
            self.best, self.at = left, now
        elif now - self.at > NO_PROGRESS_S:
            return True
        self.known = known
        return False

    def pause(self, seconds: float) -> None:
        """Time spent standing to look is not time without progress (exploring b3 r1 leg 4: four looks before stepping,
        all floor, ~3 s each, and the leg stalled 0.2 m from its target)."""
        self.at += seconds
