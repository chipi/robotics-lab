"""Shared loading and geometry for the stabilisation checks (STABILIZE.md groups A and B).

Independence rule: nothing here imports outpost_runner, the observatory or duck_lab. The only project code used is
`runfile.mcapio.read`, to open the .mcap records. Every number below (distances, crossings, rtf, yaw) is computed here from
the raw files: truth.jsonl, scene.xml, result.json, ticks.jsonl, scene.json and the profile's thresholds.
"""
import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path

PROFILE = Path(__file__).resolve().parents[2] / "robots" / "duck" / "profile.json"      # the repo's, wherever it is checked out (CI)
DEFAULT_RAW = Path("/work/microduck-nav-runs/r6")
DEFAULT_DATA = Path("/work/microduck-nav-runs/r6/scratch/data")

# The time a challenge allows a goal, in seconds: the `time_s` argument of each challenge's Scene(...) in
# libs/runner/src/outpost_runner/challenges.py (read there, not computed from it). result.json carries no such field; only a
# timeout's `why` echoes the number ("the time limit of 120.0 s was spent before it was reached").
TIME_ALLOWED = {"1": 60.0, "2": 60.0, "3": 75.0, "4": 75.0, "14": 90.0, "15": 90.0, "24": 90.0, "25": 120.0, "26": 120.0,
                "27": 90.0, "28": 90.0, "29": 90.0, "30": 120.0, "31": 90.0}


OVERHEAD_M = json.loads(PROFILE.read_text())["footprint"]["overhead_clear_m"]


def profile() -> dict:
    p = json.loads(PROFILE.read_text())
    return {"radius_m": p["footprint"]["radius_m"], "alert_m": p["footprint"]["alert_m"], "reached_m": p["evaluator"]["reached_m"],
            "fall_z_m": p["evaluator"]["fall_z_m"], "stuck": p["locomotion"]["stuck"], "joint_names": p["joints"]["names"],
            "overhead_clear_m": p["footprint"]["overhead_clear_m"]}


# ---- geometry, from first principles ----------------------------------------------------------------------------------

def yaw_of_quat(w, x, y, z) -> float:
    return math.atan2(2 * (w * z + x * y), 1 - 2 * (y * y + z * z))


def point_to_box(px, py, cx, cy, hx, hy, yaw) -> float:
    """Distance in the floor plane from a point to a rotated rectangle's outline, 0 on it, negative inside (how far in)."""
    c, s = math.cos(yaw), math.sin(yaw)
    dx, dy = px - cx, py - cy
    u, v = c * dx + s * dy, -s * dx + c * dy
    ox, oy = abs(u) - hx, abs(v) - hy
    if ox <= 0 and oy <= 0:
        return max(ox, oy)
    return math.hypot(max(ox, 0.0), max(oy, 0.0))


def box_corners(cx, cy, hx, hy, yaw):
    c, s = math.cos(yaw), math.sin(yaw)
    return [(cx + c * a - s * b, cy + s * a + c * b) for a, b in ((hx, hy), (-hx, hy), (-hx, -hy), (hx, -hy))]


def angle_diff_mod(a: float, b: float, period: float) -> float:
    d = (a - b) % period
    return min(d, period - d)


# ---- scene.xml: the room the simulator ran ----------------------------------------------------------------------------

class SceneXmlError(Exception):
    pass


def parse_scene_xml(path: Path) -> list:
    """Every box geom of the worldbody: name, centre, z range, half sizes, yaw (rad), and whether it is floor (its top at
    or under the floor plane). Anything other than an upright box is refused, so a run with such a geom is skipped, not
    mis-measured."""
    root = ET.parse(path).getroot()
    wb = root.find("worldbody")
    out = []
    for g in wb.iter("geom"):
        t = g.get("type", "sphere")
        if t != "box":
            raise SceneXmlError(f"{path}: geom {g.get('name')} is a {t}, not a box")
        for bad in ("euler", "axisangle", "xyaxes", "zaxis", "fromto"):
            if g.get(bad) is not None:
                raise SceneXmlError(f"{path}: geom {g.get('name')} uses {bad}")
        size = [float(v) for v in g.get("size").split()]
        pos = [float(v) for v in (g.get("pos") or "0 0 0").split()]
        q = [float(v) for v in (g.get("quat") or "1 0 0 0").split()]
        n = math.sqrt(sum(v * v for v in q))
        q = [v / n for v in q]
        if abs(q[1]) > 1e-3 or abs(q[2]) > 1e-3:
            raise SceneXmlError(f"{path}: geom {g.get('name')} is tilted")
        out.append({"name": g.get("name"), "cx": pos[0], "cy": pos[1], "z0": pos[2] - size[2], "z1": pos[2] + size[2],
                    "hx": size[0], "hy": size[1], "yaw": yaw_of_quat(*q), "floor": pos[2] + size[2] <= 0.0005})
    return out


def room_boxes(boxes: list) -> list:
    return [b for b in boxes if not b["floor"]]


def obstacles(boxes: list) -> list:
    """The boxes the duck can hit: not the floor, and not an underside above the profile's overhead_clear_m (a seat the duck walks
    under)."""
    return [b for b in boxes if not b["floor"] and b["z0"] < OVERHEAD_M]


def nearest_obstacle(x, y, obs: list):
    best = (math.inf, None)
    for b in obs:
        d = point_to_box(x, y, b["cx"], b["cy"], b["hx"], b["hy"], b["yaw"])
        if d < best[0]:
            best = (d, b["name"])
    return best


# ---- the raw run -------------------------------------------------------------------------------------------------------

class Run:
    """One raw run directory (result.json, truth.jsonl, scene.xml, ticks.jsonl) and, if it was imported, its record."""

    def __init__(self, raw_dir: Path, raw_root: Path, data_root: Path):
        self.dir = Path(raw_dir)
        self.rel = str(self.dir.relative_to(raw_root))
        self.data_root = Path(data_root)
        self.result = json.loads((self.dir / "result.json").read_text())
        self._truth = self._xml = self._scene_json = self._record = self._ticks = None
        self.truth_has_t = None

    @property
    def challenge(self) -> str:
        return str(self.result["challenge"])

    @property
    def truth(self) -> list:
        """truth.jsonl rows, slimmed: t (truth axis), sim, wall (ns), x, y, z, touches."""
        if self._truth is None:
            rows = []
            with open(self.dir / "truth.jsonl") as fh:
                for line in fh:
                    r = json.loads(line)
                    rows.append({"t": r.get("t"), "sim": r.get("sim_time"), "wall": r["wall_ns"], "x": r["pose"][0], "y": r["pose"][1],
                                 "z": r["z"], "touches": r.get("touches") or []})
            # the first runs (2026-12-01) have no `t` or `sim_time`: t is then the wall clock from the first sample
            self.truth_has_t = bool(rows) and rows[0]["t"] is not None
            if rows and rows[0]["t"] is None:
                for x in rows:
                    x["t"] = round((x["wall"] - rows[0]["wall"]) / 1e9, 3)
            self._truth = rows
        return self._truth

    @property
    def has_xml(self) -> bool:
        return (self.dir / "scene.xml").exists()

    @property
    def boxes(self) -> list:
        if self._xml is None:
            self._xml = parse_scene_xml(self.dir / "scene.xml")
        return self._xml

    @property
    def scene_json_path(self) -> Path:
        return self.data_root / "scenes" / self.result["scene"] / "scene.json"

    @property
    def scene_json(self):
        if self._scene_json is None:
            p = self.scene_json_path
            self._scene_json = json.loads(p.read_text()) if p.exists() else False
        return self._scene_json or None

    @property
    def record_dir(self) -> Path:
        return self.data_root / "runs" / self.result["run"]

    @property
    def record(self):
        """The imported run's records as (t, kind, payload) tuples, or None."""
        if self._record is None:
            from runfile import mcapio
            d = self.record_dir
            self._record = mcapio.read(d) if (d / "run.mcap").exists() else False
        return self._record or None

    @property
    def ticks(self) -> list:
        if self._ticks is None:
            rows = []
            with open(self.dir / "ticks.jsonl") as fh:
                for line in fh:
                    if '"wall_ns"' in line and ('"stalled"' in line or '"stuck"' in line or '"reached"' in line):
                        try:
                            rows.append(json.loads(line))
                        except ValueError:
                            pass
            self._ticks = rows
        return self._ticks

    def started_ns(self):
        rec = self.record
        return rec[0][2]["started_at_ns"] if rec else None

    def record_events(self, kind: str) -> list:
        rec = self.record or []
        return [(t, p) for t, k, p in rec if k == "event" and p.get("kind") == kind]

    def alerts(self) -> list:
        """The record's proximity_alert anomaly events: (record t, values)."""
        out = []
        for t, p in self.record_events("anomaly"):
            raw = p.get("raw") or {}
            if raw.get("anomaly") == "proximity_alert":
                out.append((t, raw.get("values") or {}))
        return out

    def evaluated(self):
        ev = self.record_events("evaluated")
        return ev[0] if ev else None

    def current_format(self) -> bool:
        """The record was written by the importer that puts the evaluator's contact list and the alerts in (2026-12-03)."""
        j = self.evaluated()
        return bool(j and "contacts_by" in ((j[1].get("raw")) or {}))


def discover(raw_root: Path, data_root: Path, only: str | None = None) -> list:
    """Every raw run directory under raw_root, skipping the scratch dir and worktree copies (wt*). `only` keeps the paths that
    start with it, relative to raw_root."""
    raw_root = Path(raw_root)
    out = []
    for p in sorted(raw_root.rglob("result.json")):
        rel = p.relative_to(raw_root).parts
        if rel[0] == "scratch" or rel[0].startswith("wt") or rel[0] == "data":
            continue
        if only and not str(p.parent.relative_to(raw_root)).startswith(only):
            continue
        if not (p.parent / "truth.jsonl").exists():
            continue
        out.append(Run(p.parent, raw_root, data_root))
    return out


def dist_to_goal(run: Run, row) -> float:
    g = run.result["goal"]
    return math.hypot(row["x"] - g[0], row["y"] - g[1])


def clock_rtf(truth: list):
    """Whole-run real-time factor: simulator seconds over wall seconds between the first and last truth sample."""
    w = (truth[-1]["wall"] - truth[0]["wall"]) / 1e9
    if truth[0]["sim"] is None or w <= 0:
        return None
    return (truth[-1]["sim"] - truth[0]["sim"]) / w


# ---- results -----------------------------------------------------------------------------------------------------------

class Result:
    def __init__(self, sid: str, what: str):
        self.sid, self.what = sid, what
        self.applicable = 0        # runs where the statement could be tested
        self.skipped = {}          # reason -> count
        self.violations = []       # strings, with the run
        self.info = {}             # numbers worth reporting

    def skip(self, why: str):
        self.skipped[why] = self.skipped.get(why, 0) + 1

    def bad(self, run, msg: str):
        self.violations.append(f"{run.rel}: {msg}")

    def status(self) -> str:
        if self.violations:
            return "BROKEN"
        return "NO CASES" if self.applicable == 0 else "HOLDS"

    def line(self) -> str:
        return f"{self.sid} {self.status()}: {self.what} | tested {self.applicable} | violations {len(self.violations)} | skipped {self.skipped}"


def print_results(results: list, as_json: str | None = None):
    for r in results:
        print(r.line())
        for v in r.violations[:12]:
            print("    VIOLATION", v)
        if len(r.violations) > 12:
            print(f"    ... and {len(r.violations) - 12} more")
        for k, v in r.info.items():
            print(f"    info {k}: {v}")
    if as_json:
        Path(as_json).write_text(json.dumps([{"id": r.sid, "status": r.status(), "what": r.what, "tested": r.applicable,
                                              "violations": r.violations, "skipped": r.skipped, "info": r.info}
                                             for r in results], indent=1, default=str))


# ---- the true shortest way to a goal, for "getting closer" ------------------------------------------------------------

class PathField:
    """Distance along the shortest free path to `goal` from every cell of the floor, on a `cell` m grid with 16-neighbour moves
    (the longest straight-line error of that metric is about 1.5 %), the free floor being the floor boxes less everything
    within `radius` of an obstacle outline. Built once per run from scene.xml alone."""

    NEIGH = [(1, 0, 1.0), (0, 1, 1.0), (-1, 0, 1.0), (0, -1, 1.0), (1, 1, math.sqrt(2)), (1, -1, math.sqrt(2)),
             (-1, 1, math.sqrt(2)), (-1, -1, math.sqrt(2)), (2, 1, math.sqrt(5)), (1, 2, math.sqrt(5)), (2, -1, math.sqrt(5)),
             (1, -2, math.sqrt(5)), (-2, 1, math.sqrt(5)), (-1, 2, math.sqrt(5)), (-2, -1, math.sqrt(5)), (-1, -2, math.sqrt(5))]

    def __init__(self, boxes: list, goal, radius: float, cell: float = 0.02):
        import heapq
        obs = obstacles(boxes)
        floors = [b for b in boxes if b["floor"]]
        pts = [(b["cx"], b["cy"], b["hx"] + b["hy"]) for b in boxes]
        self.x0 = min(p[0] - p[2] for p in pts) - 0.1
        self.y0 = min(p[1] - p[2] for p in pts) - 0.1
        self.cell = cell
        self.nx = int((max(p[0] + p[2] for p in pts) + 0.1 - self.x0) / cell) + 1
        self.ny = int((max(p[1] + p[2] for p in pts) + 0.1 - self.y0) / cell) + 1
        self.radius = radius
        free = bytearray(self.nx * self.ny)
        near = [b for b in obs]
        for j in range(self.ny):
            y = self.y0 + j * cell
            for i in range(self.nx):
                x = self.x0 + i * cell
                if not any(point_to_box(x, y, f["cx"], f["cy"], f["hx"], f["hy"], f["yaw"]) <= 0 for f in floors):
                    continue
                if any(point_to_box(x, y, b["cx"], b["cy"], b["hx"], b["hy"], b["yaw"]) < radius for b in near):
                    continue
                free[j * self.nx + i] = 1
        self.free = free
        INF = float("inf")
        dist = [INF] * (self.nx * self.ny)
        gi, gj = round((goal[0] - self.x0) / cell), round((goal[1] - self.y0) / cell)
        start = self._nearest_free(gi, gj)
        self.goal_snap = None if start is None else math.hypot((start[0] - gi) * cell, (start[1] - gj) * cell)
        if start is not None:
            s = start[1] * self.nx + start[0]
            dist[s] = 0.0
            heap = [(0.0, s)]
            nx, ny = self.nx, self.ny
            while heap:
                d, u = heapq.heappop(heap)
                if d > dist[u]:
                    continue
                ui, uj = u % nx, u // nx
                for di, dj, w in self.NEIGH:
                    vi, vj = ui + di, uj + dj
                    if 0 <= vi < nx and 0 <= vj < ny:
                        v = vj * nx + vi
                        if free[v]:
                            nd = d + w * cell
                            if nd < dist[v]:
                                dist[v] = nd
                                heapq.heappush(heap, (nd, v))
        self.dist = dist

    def _nearest_free(self, gi, gj, reach=15):
        best = None
        for dj in range(-reach, reach + 1):
            for di in range(-reach, reach + 1):
                i, j = gi + di, gj + dj
                if 0 <= i < self.nx and 0 <= j < self.ny and self.free[j * self.nx + i]:
                    d = math.hypot(di, dj)
                    if best is None or d < best[0]:
                        best = (d, (i, j))
        return best[1] if best else None

    def left(self, x, y, reach=6):
        """Path length left from (x, y): the best free cell within `reach` cells, plus the hop to it."""
        gi, gj = round((x - self.x0) / self.cell), round((y - self.y0) / self.cell)
        best = math.inf
        for dj in range(-reach, reach + 1):
            for di in range(-reach, reach + 1):
                i, j = gi + di, gj + dj
                if 0 <= i < self.nx and 0 <= j < self.ny:
                    d = self.dist[j * self.nx + i]
                    if d < math.inf:
                        best = min(best, d + math.hypot(self.x0 + i * self.cell - x, self.y0 + j * self.cell - y))
        return best
