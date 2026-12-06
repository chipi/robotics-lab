"""Axial or radial: which reading of the depth sensor's ranges puts its returns on the real boxes? (RFC-0035 section 10: with the
odometry right, mapd's grid reads about 3 % long and the navigator's memory about 2 % short, from the same frames.) For each run with
scene.xml: every recorded depth frame through the navigator's own Tof8x8, once reading each zone's range along its beam (radial, how
the simulator reports it) and once along the optical axis (axial, `maploc`'s default), its obstacle returns within LAYER_M placed at
the run's true pose (the tick nearest the frame). Each return's offset from the trunk is stretched by s; the s whose returns sit
nearest the real box faces (median distance) says how far that reading puts walls off: s < 1, too far. The recorded frames are the
navigator's, after the run's simulated impairment (a random scale within 2 % and bias within 2 cm per run); both readings share them.
Usage: nice robots/duck/.venv/bin/python scripts/stabilize/range_kind.py [PREFIX]"""
import bisect
import math
import statistics
import sys

sys.path.insert(0, "/work/robotics-lab/main/scripts/stabilize")
from common import DEFAULT_DATA, DEFAULT_RAW, discover, nearest_obstacle, obstacles  # noqa: E402
from duck_lab.nav.run import LAYER_M  # noqa: E402
from duck_lab.plugins.tof8x8 import Tof8x8  # noqa: E402
from duck_lab.profile import load  # noqa: E402
from runfile import mcapio  # noqa: E402

SCALES = [round(0.80 + 0.005 * i, 3) for i in range(81)]
EVERY = 3                        # every third frame: 5 Hz is plenty for a wall seen over seconds
PROFILE = load("sim")
SENSORS = {k: Tof8x8(PROFILE, mount={"pitch_offset_deg": PROFILE.sensors.tof8x8.mount.pitch_offset_deg, "range_kind": k})
           for k in ("radial", "axial")}


def compose(a, p):
    c, s = math.cos(a[2]), math.sin(a[2])
    return (a[0] + c * p[0] - s * p[1], a[1] + s * p[0] + c * p[1])


KINDS = (*SENSORS, "radial@belief")      # the last: radial, placed at the pose the navigator used (the frame's own), as its memory was
best = {k: [] for k in KINDS}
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
    rel = {k: [] for k in KINDS}              # (trunk pose in the world, a return's offset from the trunk in the world's axes)
    frames = [(t, p) for t, k, p in recs if k == "depth_frame" and "state" in p]
    for t, p in frames[::EVERY]:
        i = min(bisect.bisect_left(tt, t), len(tt) - 1)
        if i and abs(tt[i - 1] - t) < abs(tt[i] - t):
            i -= 1
        if abs(tt[i] - t) > 0.15:
            continue
        x, y, yaw = ticks[i][1][:3]
        trunk = compose(ep, (x, y))
        heading = yaw + ep[2]
        st = p["state"]
        state = {"imu": {"quat": st["quat"]}, "frames": {"tof": st["tof"]}, "odom": {"position": [0.0, 0.0, st["odom_z"]]}}
        frame = {"rows": p["rows"], "cols": p["cols"], "distance_mm": p["distance_mm"], "status": p["status"]}
        for k, sensor in SENSORS.items():
            for ax, ay in sensor.obstacle_points(frame, state, within_m=LAYER_M):
                c, s_ = math.cos(heading), math.sin(heading)
                rel[k].append((trunk, (c * ax - s_ * ay, s_ * ax + c * ay)))
                if k == "radial" and p.get("pose"):
                    bx, by, byaw = p["pose"][:3]
                    cb, sb = math.cos(byaw + ep[2]), math.sin(byaw + ep[2])
                    rel["radial@belief"].append((compose(ep, (bx, by)), (cb * ax - sb * ay, sb * ax + cb * ay)))
    if min(len(v) for v in rel.values()) < 50:
        continue
    line = []
    for k, pts in rel.items():
        med = {s: statistics.median(abs(nearest_obstacle(tr[0] + s * d[0], tr[1] + s * d[1], obs)[0]) for tr, d in pts)
               for s in SCALES}
        b = min(med, key=med.get)
        best[k].append(b)
        line.append(f"{k} {len(pts)} returns: off {med[1.0] * 100:.1f} cm as read, {med[b] * 100:.1f} cm at s {b}")
    print(" | ".join(line) + f" | {run.rel}")
for k, v in best.items():
    if v:
        q = statistics.quantiles(v, n=4) if len(v) >= 4 else (min(v), max(v))
        print(f"{k.upper()}: {len(v)} runs; best s median {statistics.median(v)} (quartiles {q[0]}, {q[-1]}), range {min(v)} .. {max(v)}")
