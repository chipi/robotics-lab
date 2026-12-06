"""Where do the radial readings fall short (range_kind.py: at the true pose they sit about 3 % near)? Each obstacle return, read radial
by the navigator's Tof8x8 and placed at the run's true pose, gets its signed distance to the nearest real box face (positive: in
front of the face, short of it; negative: inside a box). Binned by the zone's angle off the sensor's axis and by range. Short by the
same at every angle: an offset of the sensor or the pose. Short growing with the angle, as r * (1/cos - 1): ranges that behave
axial. Short growing with range at every angle: a scale.
Usage: nice robots/duck/.venv/bin/python scripts/stabilize/range_by_zone.py [PREFIX]"""
import bisect
import collections
import math
import statistics
import sys

sys.path.insert(0, "/work/robotics-lab/main/scripts/stabilize")
from common import DEFAULT_DATA, DEFAULT_RAW, discover, nearest_obstacle, obstacles  # noqa: E402
from duck_lab.nav.run import LAYER_M  # noqa: E402
from duck_lab.plugins.tof8x8 import Tof8x8, rotate  # noqa: E402
from duck_lab.profile import load  # noqa: E402
from runfile import mcapio  # noqa: E402

EVERY = 3
PROFILE = load("sim")
SENSOR = Tof8x8(PROFILE, mount={"pitch_offset_deg": PROFILE.sensors.tof8x8.mount.pitch_offset_deg, "range_kind": "radial"})


def compose(a, p):
    c, s = math.cos(a[2]), math.sin(a[2])
    return (a[0] + c * p[0] - s * p[1], a[1] + s * p[0] + c * p[1])


def returns(frame, state):
    """obstacle_points with each return's zone and range kept: (zone, r, ahead, left)."""
    height, q = SENSOR.sensor_pose(state)
    sx, sy = SENSOR.sensor_offset(state)
    w, x, y, z = state["imu"]["quat"]
    yaw = math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))
    c, s_ = math.cos(-yaw), math.sin(-yaw)
    for i, beam in enumerate(SENSOR.beams):
        if frame["status"][i] not in SENSOR.valid or frame["distance_mm"][i] <= 0:
            continue
        r = SENSOR.along_beam(frame["distance_mm"][i], beam)
        d = rotate(q, beam)
        hx, hy = r * d[0], r * d[1]
        h = math.hypot(hx, hy)
        zz = height + r * d[2]
        if h > LAYER_M or zz > SENSOR.overhead_m or zz < SENSOR.floor_margin_m + SENSOR.floor_margin_per_m * h:
            continue
        yield i, r, sx + c * hx - s_ * hy, sy + s_ * hx + c * hy


by_angle = collections.defaultdict(list)
by_range = collections.defaultdict(list)
for run in discover(DEFAULT_RAW, DEFAULT_DATA, sys.argv[1] if len(sys.argv) > 1 else None):
    if not (run.dir / "scene.xml").exists() or not (run.record_dir / "run.mcap").exists():
        continue
    try:
        obs = obstacles(run.boxes)
    except Exception:
        continue
    recs = list(mcapio.read(run.record_dir))
    ep = next((p["map_to_world"] for t, k, p in recs if k == "epoch"), None)
    ticks = [(t, p["truth"]) for t, k, p in recs if k == "tick" and p.get("truth")]
    if ep is None or not ticks:
        continue
    tt = [t for t, _ in ticks]
    for t, p in [(t, p) for t, k, p in recs if k == "depth_frame" and "state" in p][::EVERY]:
        i = min(bisect.bisect_left(tt, t), len(tt) - 1)
        if i and abs(tt[i - 1] - t) < abs(tt[i] - t):
            i -= 1
        if abs(tt[i] - t) > 0.15:
            continue
        x, y, yaw = ticks[i][1][:3]
        trunk, heading = compose(ep, (x, y)), yaw + ep[2]
        st = p["state"]
        state = {"imu": {"quat": st["quat"]}, "frames": {"tof": st["tof"]}, "odom": {"position": [0.0, 0.0, st["odom_z"]]}}
        frame = {"rows": p["rows"], "cols": p["cols"], "distance_mm": p["distance_mm"], "status": p["status"]}
        c, s_ = math.cos(heading), math.sin(heading)
        for zone, r, ax, ay in returns(frame, state):
            d = nearest_obstacle(trunk[0] + c * ax - s_ * ay, trunk[1] + s_ * ax + c * ay, obs)[0]
            if abs(d) > 0.15:              # not this wall's return: clutter, or a box the scene file does not hold
                continue
            off = math.degrees(math.acos(max(-1.0, min(1.0, SENSOR.beams[zone][0]))))
            by_angle[round(off / 5) * 5].append((d, r))
            by_range[round(r, 1)].append(d)

print("off-axis (deg) | returns | median signed distance, cm (+ short of the face) | median range, m | r*(1/cos-1), cm at that range")
for a in sorted(by_angle):
    ds, rs = [d for d, _ in by_angle[a]], [r for _, r in by_angle[a]]
    rm = statistics.median(rs)
    print(f"{a:>5} | {len(ds):6} | {statistics.median(ds) * 100:+.2f} | {rm:.2f} | {rm * (1 / math.cos(math.radians(a)) - 1) * 100:.2f}")
print("\nrange (m) | returns | median signed distance, cm")
for r in sorted(by_range):
    if len(by_range[r]) >= 50:
        print(f"{r:>4} | {len(by_range[r]):6} | {statistics.median(by_range[r]) * 100:+.2f}")
