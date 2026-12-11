"""Did the duck's body touch an obstacle, by MuJoCo's own collision? A run's recorded world (its scene.xml, the file the body
server simulated) posed at every truth sample (trunk position and orientation, the 15 joint positions) and MuJoCo's collision
run on it: a contact is a duck collision geom penetrating an obstacle (--obstacles, the scene's names; without it a world box
whose top is above z 0); the gap is the distance from the duck's collision geoms to the nearest obstacle, and `pairs` gives
the trunk's distance beside the body's gap at each posed sample (what a proximity alert is placed from). The evaluator's own
number (a circle of footprint.radius_m round the trunk) is a proximity alert, not a contact (ADR-0029).

    /work/pollen/microduck_rl/.venv/bin/python robots/duck/sim/contacts.py <run dir> [...] [--json] [--key STAND] [--scene F]
        [--obstacles a,b,...]

A run dir needs scene.xml and truth.jsonl; times are the run's clock, the rows' `t` (run_t). Rows without `joints` (runs before 2026-12-02)
are posed at --key's keyframe joints, and the output says so. --scene: the world for a run that has no scene.xml of its own (the
scenario's file is rewritten by the seed's next run: only right after the run is it the same world).

Not covered: the truth is sampled at 20 Hz, so a touch shorter than 50 ms between two samples is missed; the backlash hinges
(+-1 deg, not recorded) are at 0; the pose is the sample's, not integrated, so a contact is one the recorded pose has. The
simulator's own touches (the body server's touches op, patches/body-server-touches.patch) have none of these limits: where a
run has them, they decide contact and this gives the gaps."""

import argparse
import json
import os
import re
import sys
import tempfile
from pathlib import Path

import mujoco
import numpy as np
from scipy.spatial import ConvexHull

PROFILE = Path(__file__).resolve().parents[1] / "profile.json"
NEAR_M = 0.30            # obstacles farther than this from the trunk are not measured (the gap is only wanted near one)
REACH_M = 0.15           # a sample with the trunk farther than this from every obstacle is not posed: the body reached 0.1175 m
                         # from the trunk at most over a walking run's 1262 samples (the advisor's measure, ch24-s2, 2026-12-02)


def world(scene_xml: Path) -> mujoco.MjModel:
    """The scene file in a folder of its own with `assets` linked beside it (the robot's meshdir is relative to the scene)."""
    text = scene_xml.read_text()
    inc = re.search(r'<include file="([^"]+)"', text)
    if not inc:
        raise SystemExit(f"{scene_xml}: no robot include; not a outpost_runner scene file")
    with tempfile.TemporaryDirectory(prefix="contacts-") as tmp:
        d = Path(tmp)
        os.symlink(Path(inc.group(1)).parent / "assets", d / "assets")
        (d / "scene.xml").write_text(text)
        return mujoco.MjModel.from_xml_path(str(d / "scene.xml"))


def parts(m: mujoco.MjModel, obstacles: set | None = None) -> tuple:
    """(duck geoms that collide with a world box, obstacle geoms). The obstacles are the scene's own names when given (a raised
    floor slab is not one); without them, world boxes whose top is above z 0, which takes a raised slab for an obstacle."""
    duck = [g for g in range(m.ngeom) if m.geom_bodyid[g] != 0 and (m.geom_contype[g] & 1 or m.geom_conaffinity[g] & 1)]
    world = [g for g in range(m.ngeom) if m.geom_bodyid[g] == 0 and m.geom_type[g] == mujoco.mjtGeom.mjGEOM_BOX]
    if obstacles is not None:
        obst = [g for g in world if mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) in obstacles]
        missing = obstacles - {mujoco.mj_id2name(m, mujoco.mjtObj.mjOBJ_GEOM, g) for g in obst}
        if missing:
            raise SystemExit(f"obstacles not in the scene file: {sorted(missing)}")
        return duck, obst
    return duck, [g for g in world if m.geom_pos[g][2] + m.geom_size[g][2] > 1e-3]


def point_gap(verts: np.ndarray, pos: np.ndarray, rot: np.ndarray, half: np.ndarray) -> float:
    """The smallest signed distance from the duck's posed vertices to the box: negative inside it (by the depth). Vertices only:
    a box edge into a mesh face between vertices is not seen (the walls' edges are vertical, the meshes dense). Not
    mj_geomDistance: MuJoCo 3.10 answers 0.0 for a mesh and a box within distmax whatever the gap (2026-12-02, ch24-s2)."""
    local = (verts - pos) @ rot
    q = np.abs(local) - half
    outside = np.linalg.norm(np.maximum(q, 0.0), axis=1)
    inside = np.minimum(q.max(axis=1), 0.0)
    return float((outside + inside).min())


def hulls(m, duck: list) -> list:
    """(geom, its mesh's convex-hull vertices in the geom's frame): the shape MuJoCo collides a mesh as, a few hundred vertices
    of the mesh's thousands."""
    out = []
    for g in duck:
        if m.geom_type[g] != mujoco.mjtGeom.mjGEOM_MESH:
            continue
        i = m.geom_dataid[g]
        v = np.array(m.mesh_vert[m.mesh_vertadr[i]:m.mesh_vertadr[i] + m.mesh_vertnum[i]])
        out.append((g, v[ConvexHull(v).vertices] if len(v) > 4 else v))
    return out


def duck_verts(d, hull: list) -> np.ndarray:
    """The hulls' vertices where MuJoCo posed them (world frame)."""
    return np.concatenate([d.geom_xpos[g] + v @ d.geom_xmat[g].reshape(3, 3).T for g, v in hull])


def run_t(row: dict, t0: int) -> float:
    """A row's time on the run's clock, the sampler's (the evaluator's `proximity.t` and the simulator's `contact.first_t` are on it): the row's
    own `t`. A log from before rows carried it (until 2026-12-02) has none: seconds since its first row, `t0` its wall_ns, which the
    runner logged ~0.25 s after the sampler's start, so those times are that much early."""
    return row["t"] if "t" in row else (row["wall_ns"] - t0) / 1e9


def name(m, kind, i) -> str:
    return mujoco.mj_id2name(m, kind, i) or f"#{i}"


def check(run: Path, key: str | None, scene: Path | None, obstacles: set | None = None) -> dict:
    m = world(scene or run / "scene.xml")
    d = mujoco.MjData(m)
    names = json.loads(PROFILE.read_text())["joints"]["names"]
    adr = [(i, m.jnt_qposadr[j]) for i, n in enumerate(names) if (j := mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_JOINT, n)) >= 0]
    keyq = None
    if key:
        keyq = m.key_qpos[mujoco.mj_name2id(m, mujoco.mjtObj.mjOBJ_KEY, key)].copy()
    duck, obst = parts(m, obstacles)
    duck_set, obst_set = set(duck), set(obst)
    hull = hulls(m, duck)
    mujoco.mj_kinematics(m, d)                      # the world boxes' frames: fixed, read once
    frames = {og: (d.geom_xpos[og].copy(), d.geom_xmat[og].reshape(3, 3).copy(), m.geom_size[og].copy()) for og in obst}
    rows = [json.loads(x) for x in (run / "truth.jsonl").read_text().splitlines() if x.strip()]
    t0 = rows[0]["wall_ns"] if rows else 0
    out = {"run": str(run), "samples": len(rows), "posed": 0, "joints": "recorded", "contacts": [], "gaps": {}, "pairs": []}
    posed_by_key = 0
    for r in rows:
        x, y, _ = r["pose"]
        trunk = np.array([[x, y, r["z"]]])
        near = {og: point_gap(trunk, *frames[og]) for og in obst}
        if not near or min(near.values()) > REACH_M:
            continue
        if r.get("joints") is None:
            if keyq is None:
                continue
            d.qpos[:] = keyq
            posed_by_key += 1
        else:
            d.qpos[:] = m.qpos0
            for i, a in adr:
                d.qpos[a] = r["joints"][i]
        d.qpos[0:3] = (x, y, r["z"])
        d.qpos[3:7] = r["quat"]
        mujoco.mj_fwdPosition(m, d)
        out["posed"] += 1
        t = round(run_t(r, t0), 3)
        for c in d.contact[:d.ncon]:
            g1, g2 = int(c.geom1), int(c.geom2)
            if {g1, g2} & duck_set and {g1, g2} & obst_set and c.dist < 0:
                dg, og = (g1, g2) if g1 in duck_set else (g2, g1)
                out["contacts"].append({"t": t, "depth_m": round(-float(c.dist), 4), "obstacle": name(m, mujoco.mjtObj.mjOBJ_GEOM, og),
                                        "part": name(m, mujoco.mjtObj.mjOBJ_BODY, m.geom_bodyid[dg]),
                                        "pos": [round(float(v), 4) for v in c.pos]})
        verts, body = None, None
        for og in obst:
            o = name(m, mujoco.mjtObj.mjOBJ_GEOM, og)
            if near[og] > NEAR_M:
                continue
            verts = duck_verts(d, hull) if verts is None else verts
            gap = point_gap(verts, *frames[og])
            body = gap if body is None else min(body, gap)
            if o not in out["gaps"] or gap < out["gaps"][o]["gap_m"]:
                out["gaps"][o] = {"gap_m": round(float(gap), 4), "t": t}
        # what a proximity alert is placed from: the trunk's distance (the circle's measure) beside the body's gap, per sample
        out["pairs"].append({"t": t, "trunk_m": round(float(min(near.values())), 4), "body_m": round(float(body), 4)})
    if posed_by_key:
        out["joints"] = f"not recorded: the {posed_by_key} samples near an obstacle posed at keyframe {key}"
    elif not any(r.get("joints") is not None for r in rows):
        out["joints"] = "none recorded: no samples checked (give --key)"
    return out


def summary(o: dict) -> str:
    c = o["contacts"]
    head = f"{o['run']}  samples {o['samples']}  joints: {o['joints']}"
    if c:
        deep = max(c, key=lambda e: e["depth_m"])
        touch = (f"CONTACT {len({e['t'] for e in c})} samples, {c[0]['t']}-{c[-1]['t']} s, deepest {deep['depth_m'] * 1000:.1f} mm "
                 f"({deep['part']} into {deep['obstacle']} at {deep['t']} s)")
    else:
        touch = "no contact"
    near = sorted(o["gaps"].items(), key=lambda kv: kv[1]["gap_m"])[:3]
    return head + "\n  " + touch + "\n  nearest: " + ", ".join(f"{k} {v['gap_m'] * 1000:.1f} mm at {v['t']} s" for k, v in near)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("runs", nargs="+", type=Path)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--key", default=None, help="a keyframe's joints for samples with none recorded (INIT, STAND, SIT, FOLD)")
    ap.add_argument("--scene", type=Path, default=None)
    ap.add_argument("--obstacles", default=None, help="the scene's obstacle names, comma separated (outpost_runner passes its Scene's boxes)")
    a = ap.parse_args()
    obstacles = set(a.obstacles.split(",")) if a.obstacles else None
    results = [check(r, a.key, a.scene, obstacles) for r in a.runs]
    print(json.dumps(results) if a.json else "\n".join(summary(o) for o in results))
    return 0


if __name__ == "__main__":
    sys.exit(main())
