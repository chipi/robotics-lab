"""A lighter copy of a robot's meshes for the pages (docs/wip/RENDER-PERF.md, Part 3): numpy only, so `from_mjcf.py` needs nothing MuJoCo does not bring.

The duck's meshes are 430,000 triangles in 38 files and a page draws 70 of them, 800,000 triangles a frame: a software-GL machine (the tests, CI, a laptop
without a GPU) spends hundreds of milliseconds on each frame. `lighten` merges the vertices of a mesh that fall in one cell of a grid (the cell size is
searched until the mesh has about the triangles asked for) and puts each merged vertex where the quadric error of its cell's planes is least; faces that
collapse are dropped. `measure` is the check that the copy still looks like the original: its bounding box, its volume, and the distance between the
two surfaces both ways (exact point to triangle distances for points sampled on each), and `lighten_all` refines a mesh until that check passes.
"""

import numpy as np

GROWTHS = (1.35, 1.3, 1.4, 1.25, 1.45, 1.2, 1.5)      # how much finer the next attempt is; another is tried for a file whose attempts included a knife-edge decision
SCHEDULES = [(st, g) for st in (1.0, 0.9, 1.1, 0.8, 1.2, 0.7) for g in GROWTHS]       # (the first attempt's share of the file's budget, the growth)
MIN_TRIANGLES = 160        # a mesh with fewer keeps what it has
BBOX_M, HAUSDORFF_M, VOLUME = 0.003, 0.005, 0.05                 # the published bounds: what `check` holds every file to
# what the generator refines to: stricter than the bounds, so that no file ends at a bound and no refine decision sits on one (a float that differs
# in its last bits on another numpy must not change which file is refined, hence the manifest the CI diffs)
REFINE_BBOX_M, REFINE_HAUSDORFF_M, REFINE_VOLUME = 0.0025, 0.004, 0.04
MARGIN_M, MARGIN_VOLUME = 0.00025, 0.0025                        # a decision is knife-edge when moving a metric by this much would flip it


def _cluster(v: np.ndarray, f: np.ndarray, h: float) -> tuple:
    lo = v.min(axis=0)
    cell = np.floor((v - lo) / h).astype(np.int64)
    key = cell[:, 0] + 100003 * cell[:, 1] + 100003 * 100003 * cell[:, 2]
    uk, inv = np.unique(key, return_inverse=True)
    m = len(uk)
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    nrm = np.cross(b - a, c - a)
    area = np.linalg.norm(nrm, axis=1)
    nn = nrm / np.where(area > 0, area, 1)[:, None]
    p = np.concatenate([nn, (-(nn * a).sum(axis=1))[:, None]], axis=1)
    K = (p[:, :, None] * p[:, None, :]) * area[:, None, None]
    Q = np.zeros((m, 4, 4))
    for k in range(3):
        np.add.at(Q, inv[f[:, k]], K)
    cnt = np.bincount(inv, minlength=m).astype(float)
    mean = np.zeros((m, 3))
    np.add.at(mean, inv, v)
    mean /= cnt[:, None]
    A, bvec = Q[:, :3, :3], Q[:, :3, 3]
    lam = 1e-3 * (np.trace(A, axis1=1, axis2=2) / 3 + 1e-12)             # toward the cell's middle where the planes do not say (a flat cell)
    x = np.linalg.solve(A + lam[:, None, None] * np.eye(3), (-bvec + lam[:, None] * mean)[:, :, None])[:, :, 0]
    x = np.clip(x, mean - h, mean + h)
    nf = inv[f]
    nf = nf[(nf[:, 0] != nf[:, 1]) & (nf[:, 1] != nf[:, 2]) & (nf[:, 0] != nf[:, 2])]
    _, first = np.unique(np.sort(nf, axis=1), axis=0, return_index=True)
    nf = nf[np.sort(first)]
    used = np.unique(nf)
    remap = -np.ones(m, dtype=np.int64)
    remap[used] = np.arange(len(used))
    return x[used], remap[nf]


def lighten(v: np.ndarray, f: np.ndarray, target: int) -> tuple:
    """(vertices, faces) with about `target` triangles (at most, when the grid search can get there), or the mesh itself when it has no more."""
    v, f = np.asarray(v, dtype=np.float64), np.asarray(f, dtype=np.int64)
    if len(f) <= max(target, MIN_TRIANGLES):
        return v, f
    target = max(target, MIN_TRIANGLES)
    ext = float((v.max(axis=0) - v.min(axis=0)).max())
    lo, hi = ext / 400, ext / 2
    best = _cluster(v, f, hi)
    for _ in range(14):
        h = (lo * hi) ** 0.5
        nv, nf = _cluster(v, f, h)
        if len(nf) > target:
            lo = h
        else:
            hi, best = h, (nv, nf)
    return best if len(best[1]) else (v, f)


def _sample(v: np.ndarray, f: np.ndarray, n: int) -> np.ndarray:
    """n points on the surface, by area, from a fixed seed (the same copy checks the same points)."""
    a, b, c = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    area = np.linalg.norm(np.cross(b - a, c - a), axis=1)
    rng = np.random.default_rng(0)
    k = rng.choice(len(f), size=n, p=area / area.sum()) if area.sum() > 0 else rng.integers(0, len(f), n)
    u = rng.random((n, 2))
    flip = u.sum(axis=1) > 1
    u[flip] = 1 - u[flip]
    return a[k] + u[:, :1] * (b[k] - a[k]) + u[:, 1:] * (c[k] - a[k])


def _distance(points: np.ndarray, v: np.ndarray, f: np.ndarray, chunk: int = 48) -> np.ndarray:
    """The distance from each point to the nearest triangle (Ericson's closest point on a triangle, all triangles per chunk of points)."""
    A, B, C = v[f[:, 0]], v[f[:, 1]], v[f[:, 2]]
    ab, ac = B - A, C - A
    d1, d2, d3 = (ab * ab).sum(1), (ab * ac).sum(1), (ac * ac).sum(1)
    det = d1 * d3 - d2 * d2
    out = np.empty(len(points))
    for s in range(0, len(points), chunk):
        p = points[s:s + chunk, None, :]
        ap = p - A
        e1, e2 = (ap * ab).sum(2), (ap * ac).sum(2)
        with np.errstate(divide="ignore", invalid="ignore"):
            s_ = (d3 * e1 - d2 * e2) / det
            t_ = (d1 * e2 - d2 * e1) / det
            s_ = np.where(det > 1e-24, s_, 0.0)
            t_ = np.where(det > 1e-24, t_, 0.0)
        inside = (s_ >= 0) & (t_ >= 0) & (s_ + t_ <= 1)
        # outside the face: the nearest point is on one of its three edges (or a vertex), clamped on each
        best = np.where(inside, ((ap - s_[..., None] * ab - t_[..., None] * ac) ** 2).sum(2), np.inf)
        for P0, E, dd in ((A, ab, d1), (A, ac, d3), (B, C - B, ((C - B) ** 2).sum(1))):
            w = np.clip(((p - P0) * E).sum(2) / np.where(dd > 1e-24, dd, 1), 0, 1)
            best = np.minimum(best, ((p - P0 - w[..., None] * E) ** 2).sum(2))
        out[s:s + chunk] = np.sqrt(best.min(axis=1))
    return out


def _volume(v: np.ndarray, f: np.ndarray) -> float:
    return float((v[f[:, 0]] * np.cross(v[f[:, 1]], v[f[:, 2]])).sum() / 6)


def measure(v0: np.ndarray, f0: np.ndarray, v1: np.ndarray, f1: np.ndarray, samples: int = 1500) -> dict:
    """How far the copy is from the original: the largest shift of a bounding box face (m), the largest distance from a point of either surface
    to the other (m, from `samples` points of the copy and a quarter as many of the original, whose triangles are the many), the volume's relative change."""
    v0, v1 = np.asarray(v0, dtype=np.float64), np.asarray(v1, dtype=np.float64)
    bbox = float(max(np.abs(v0.min(axis=0) - v1.min(axis=0)).max(), np.abs(v0.max(axis=0) - v1.max(axis=0)).max()))
    to_copy = _distance(_sample(v0, f0, samples), v1, f1)
    to_orig = _distance(_sample(v1, f1, max(samples // 4, 100)), v0, f0)
    vol0 = _volume(v0, f0)
    vol = abs(_volume(v1, f1) - vol0) / abs(vol0) if abs(vol0) > 1e-12 else 0.0
    return {"bbox_m": bbox, "hausdorff_m": float(max(to_copy.max(), to_orig.max())), "volume": float(vol)}


def passes(m: dict, refine: bool = False) -> bool:
    """Whether a measure is inside the published bounds, or (refine=True) inside the stricter targets the generator refines to."""
    b, h, v = (REFINE_BBOX_M, REFINE_HAUSDORFF_M, REFINE_VOLUME) if refine else (BBOX_M, HAUSDORFF_M, VOLUME)
    return m["bbox_m"] <= b and m["hausdorff_m"] <= h and m["volume"] <= v


def margin(m: dict) -> float:
    """How far a refine decision is from flipping, in units of the margins (MARGIN_M, MARGIN_VOLUME): a pass flips when any one metric rises to its
    target, so it is the smallest slack; a fail flips when every failing metric falls to its target, so it is the largest excess. Under 1 is knife-edge."""
    d = [((REFINE_BBOX_M - m["bbox_m"]) / MARGIN_M), ((REFINE_HAUSDORFF_M - m["hausdorff_m"]) / MARGIN_M), ((REFINE_VOLUME - m["volume"]) / MARGIN_VOLUME)]
    return min(d) if all(x >= 0 for x in d) else max(-x for x in d if x < 0)


def lighten_all(meshes: dict, total: int) -> tuple:
    """{name: (v, f)} -> ({name: (v, f)}, {name: measure + "margin"}): each mesh gets its share of `total` triangles by its own triangle count, and is
    made finer (by GROWTHS[0] at a time; another start or growth, SCHEDULES, when that leaves a knife-edge decision) until it is inside the refine targets; a mesh that cannot get there even with every triangle is returned whole.
    The measure of a file is its last; its "margin" is the smallest `margin` over every refine decision taken for it (under 1: a knife-edge decision)."""
    have = sum(len(f) for _, f in meshes.values())
    out, report = {}, {}
    for name, (v, f) in meshes.items():
        for start, growth in SCHEDULES:             # the first schedule of attempts none of whose decisions is knife-edge
            target = max(MIN_TRIANGLES, int(len(f) * total * start / have))
            worst = float("inf")
            while True:
                nv, nf = lighten(v, f, target)
                if len(nf) >= len(f):
                    nv, nf = np.asarray(v, dtype=np.float64), np.asarray(f, dtype=np.int64)
                    m = {"bbox_m": 0.0, "hausdorff_m": 0.0, "volume": 0.0}
                    break
                m = measure(v, f, nv, nf)
                worst = min(worst, margin(m))
                if passes(m, refine=True):
                    break
                target = int(target * growth) + 1
            if worst >= 1:
                break
        out[name], report[name] = (nv, nf), {**m, "margin": worst}
    return out, report
