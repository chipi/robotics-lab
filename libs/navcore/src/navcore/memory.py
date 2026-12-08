"""What the navigator remembers of low obstacles and of drops, as plain functions on the memory's own containers (RFC-0038 step 5b).
The navigator owns the state (its `_low` dict, its `drops` list) and the locks around it; the rules here are moved unchanged from
the tick loop: the same rounding, the same comparisons, the same order."""

import math

LOW_FRAMES, LOW_CELL_M = 3, 0.05    # a low-band cell is an obstacle once this many frames saw it (sim/probes/low_persistence.py)


def persistent_low(low: dict, pts: list, pose: tuple, frame_key) -> list:
    """Low-band points (cliff.low_points, relative to the sensor) whose LOW_CELL_M cell LOW_FRAMES different frames have now seen:
    one frame's low return is floor noise as often as not, a low box is there in every frame. `low` maps a cell to the frame keys
    that saw it and is updated here; frame_key tells frames apart (the navigator calls this every tick, with the newest frame, often
    the same one). Returns the points to remember, as they were given."""
    c, s_ = math.cos(pose[2]), math.sin(pose[2])
    keep = []
    for ax, ay in pts:
        q = (pose[0] + c * ax - s_ * ay, pose[1] + s_ * ax + c * ay)
        frames = low.setdefault((round(q[0] / LOW_CELL_M), round(q[1] / LOW_CELL_M)), set())
        frames.add(frame_key)
        if len(frames) >= LOW_FRAMES:
            keep.append((ax, ay))
    return keep


def moved_low(low: dict, mv) -> dict:
    """The low cells re-placed by mv (a map-frame point to a point): each cell's frames kept, cells that land together pooled."""
    out = {}
    for (cx, cy), frames in list(low.items()):
        q = mv((cx * LOW_CELL_M, cy * LOW_CELL_M))
        out.setdefault((round(q[0] / LOW_CELL_M), round(q[1] / LOW_CELL_M)), set()).update(frames)
    return out


def low_outside(low: dict, xy: tuple, radius_m: float) -> dict:
    """The low cells at least radius_m from xy."""
    return {k: v for k, v in low.items() if math.dist((k[0] * LOW_CELL_M, k[1] * LOW_CELL_M), xy) >= radius_m}


def place_drops(pts: list, at: tuple, beyond_m: tuple) -> tuple:
    """A cliff stop's drop points (x, y, distance), seen in a frame placed at `at` (x, y, yaw): the edge they make in map metres,
    and the points to remember, each drop as seen and again beyond_m further along its ray (a drop's hole goes on behind its
    edge)."""
    c, s_ = math.cos(at[2]), math.sin(at[2])
    edge = [(at[0] + c * ax - s_ * ay, at[1] + s_ * ax + c * ay) for ax, ay, _ in pts]
    drops = []
    for ax, ay, h in pts:
        for extra in (0.0,) + beyond_m:
            k = (h + extra) / h if h > 0 else 1.0
            drops.append((at[0] + k * (c * ax - s_ * ay), at[1] + k * (s_ * ax + c * ay)))
    return edge, drops
