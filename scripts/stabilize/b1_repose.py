"""B1 evidence from MuJoCo, independent of our contact code: re-pose the robot from truth.jsonl into the run's own scene.xml and
list the penetrations between a robot geom and a room box.

    nice /work/microduck-nav/.venv/bin/python scripts/stabilize/b1_repose.py --out DIR [--raw-root R] [--only PREFIX]

Run with a venv that already has mujoco (/work/microduck-nav/.venv has 3.10.0; the observatory venv has none; nothing is
installed). For each sample of truth.jsonl: free joint = pose x, y, z and the sample's quaternion, each servo joint = the sample's
joint angle (by the profile's joint names), backlash hinges 0; mj_forward; read the contacts. A sample is posed only when the trunk
centre is within 0.45 m of a box outline (a duck's parts reach well under that). Writes DIR/<run path with / as __>.json.
This script reads no outpost_runner code; it uses only json, xml and mujoco.
"""
import argparse
import hashlib
import json
import math
import os
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import mujoco

ASSETS = "/work/pollen/microduck_rl/src/mjlab_microduck/robot/microduck/assets"
PROFILE = Path("/work/robotics-lab/main/robots/duck/profile.json")
NEAR_M = 0.45


def point_to_box(px, py, b):
    c, s = math.cos(b["yaw"]), math.sin(b["yaw"])
    dx, dy = px - b["cx"], py - b["cy"]
    u, v = c * dx + s * dy, -s * dx + c * dy
    ox, oy = abs(u) - b["hx"], abs(v) - b["hy"]
    if ox <= 0 and oy <= 0:
        return max(ox, oy)
    return math.hypot(max(ox, 0.0), max(oy, 0.0))


class Models:
    """Compile each distinct scene.xml once. The robot's meshdir is relative to the scene file, so the file is copied next to an
    `assets` link, as the simulator's own launcher does."""

    def __init__(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="stab-b1-"))
        os.symlink(ASSETS, self.tmp / "assets")
        self.cache = {}

    def get(self, xml_path: Path):
        text = xml_path.read_text()
        h = hashlib.sha1(text.encode()).hexdigest()
        if h not in self.cache:
            (self.tmp / "scene.xml").write_text(text)
            m = mujoco.MjModel.from_xml_path(str(self.tmp / "scene.xml"))
            self.cache[h] = m
        return self.cache[h]

    def close(self):
        shutil.rmtree(self.tmp, ignore_errors=True)


def run_one(raw_dir: Path, models: Models, joint_names: list) -> dict:
    import xml.etree.ElementTree as ET
    m = models.get(raw_dir / "scene.xml")
    d = mujoco.MjData(m)
    # the room boxes by name, from the xml (their outlines, only to skip samples far from everything)
    boxes = []
    for g in ET.parse(raw_dir / "scene.xml").getroot().find("worldbody").iter("geom"):
        size = [float(v) for v in g.get("size").split()]
        pos = [float(v) for v in (g.get("pos") or "0 0 0").split()]
        q = [float(v) for v in (g.get("quat") or "1 0 0 0").split()]
        yaw = math.atan2(2 * (q[0] * q[3] + q[1] * q[2]), 1 - 2 * (q[2] ** 2 + q[3] ** 2))
        if pos[2] + size[2] > 0.0005:
            boxes.append({"name": g.get("name"), "cx": pos[0], "cy": pos[1], "hx": size[0], "hy": size[1], "yaw": yaw})
    obstacle_geoms = {}
    for b in boxes:
        gid = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_GEOM, b["name"])
        if gid < 0:
            raise RuntimeError(f"{raw_dir}: no geom {b['name']} in the compiled model")
        obstacle_geoms[gid] = b["name"]
    jadr = []
    for n in joint_names:
        j = mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, n)
        jadr.append(m.jnt_qposadr[j] if j >= 0 else None)
    body_name = [mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_BODY, m.geom_bodyid[g]) for g in range(m.ngeom)]
    out = {"mujoco": mujoco.__version__, "samples": 0, "posed": 0, "unmapped_joints": [n for n, a in zip(joint_names, jadr) if a is None],
           "penetrating": [], "near_obstacle_but_clear": 0}
    with open(raw_dir / "truth.jsonl") as fh:
        for i, line in enumerate(fh):
            r = json.loads(line)
            out["samples"] += 1
            x, y = r["pose"][0], r["pose"][1]
            if min(point_to_box(x, y, b) for b in boxes) > NEAR_M:
                continue
            d.qpos[:] = 0.0
            d.qpos[0:3] = (x, y, r["z"])
            d.qpos[3:7] = r["quat"]
            for a, v in zip(jadr, r["joints"]):
                if a is not None:
                    d.qpos[a] = v
            mujoco.mj_forward(m, d)
            out["posed"] += 1
            pairs = []
            for k in range(d.ncon):
                c = d.contact[k]
                g1, g2 = int(c.geom1), int(c.geom2)
                if g1 in obstacle_geoms and g2 not in obstacle_geoms and body_name[g2] != "world":
                    robot, obst = g2, g1
                elif g2 in obstacle_geoms and g1 not in obstacle_geoms and body_name[g1] != "world":
                    robot, obst = g1, g2
                else:
                    continue
                if c.dist < 0:
                    pairs.append([body_name[robot], obstacle_geoms[obst], round(-float(c.dist), 5)])
            if pairs:
                out["penetrating"].append({"i": i, "t": r.get("t"), "sim": r.get("sim_time"), "wall": r["wall_ns"], "pairs": pairs})
            else:
                out["near_obstacle_but_clear"] += 1
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw-root", default="/work/microduck-nav-runs/r6")
    ap.add_argument("--only", default=None)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    root = Path(a.raw_root)
    outdir = Path(a.out)
    outdir.mkdir(parents=True, exist_ok=True)
    joint_names = json.loads(PROFILE.read_text())["joints"]["names"]
    models = Models()
    n = 0
    try:
        for p in sorted(root.rglob("result.json")):
            rel = p.parent.relative_to(root)
            if rel.parts[0] in ("scratch", "data") or rel.parts[0].startswith("wt"):
                continue
            if a.only and not str(rel).startswith(a.only):
                continue
            if not (p.parent / "scene.xml").exists() or not (p.parent / "truth.jsonl").exists():
                continue
            dest = outdir / (str(rel).replace("/", "__") + ".json")
            if dest.exists():
                continue
            try:
                res = run_one(p.parent, models, joint_names)
            except Exception as e:      # a scene with a geom the model cannot take: say so, do not guess
                res = {"error": f"{type(e).__name__}: {e}"}
            res["rel"] = str(rel)
            dest.write_text(json.dumps(res))
            n += 1
            print(f"{rel}: posed {res.get('posed')} of {res.get('samples')}, penetrating samples {len(res.get('penetrating', []))}"
                  + (f", ERROR {res['error']}" if "error" in res else ""), flush=True)
    finally:
        models.close()
    print("done", n, "runs, EXIT=0")


if __name__ == "__main__":
    main()
