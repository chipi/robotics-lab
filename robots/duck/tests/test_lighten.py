"""lighten.py (docs/wip/RENDER-PERF.md, Part 3): the simplifier that makes the duck's display meshes, on synthetic meshes (no MuJoCo, no duck meshes).
The point-to-triangle distance against distances worked out by hand; a copy of a sphere has fewer triangles and keeps its box, its volume and its
surface within the bounds; a copy that is too coarse is caught by `measure`, and `lighten_all` refines it until it passes; a small mesh stays whole; the
same input gives the same output. Run: cd robots/duck && uv run python tests/test_lighten.py"""

import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import lighten as L  # noqa: E402

failures = []


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{str(detail)[:300]}]" if detail else ""))
    if not cond:
        failures.append(name)


def sphere(r, levels):
    t = (1 + 5 ** 0.5) / 2
    v = [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t), (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]
    f = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6), (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6),
         (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10), (8, 6, 7), (9, 8, 1)]
    v = [np.array(p, dtype=float) / np.linalg.norm(p) for p in v]
    for _ in range(levels):
        cache, nf = {}, []

        def mid(a, b):
            k = (min(a, b), max(a, b))
            if k not in cache:
                v.append((v[a] + v[b]) / 2 / np.linalg.norm((v[a] + v[b]) / 2))
                cache[k] = len(v) - 1
            return cache[k]

        for a, b, c in f:
            ab, bc, ca = mid(a, b), mid(b, c), mid(c, a)
            nf += [(a, ab, ca), (b, bc, ab), (c, ca, bc), (ab, bc, ca)]
        f = nf
    return np.array(v) * r, np.array(f)


tri_v = np.array([[0, 0, 0], [1, 0, 0], [0, 1, 0]], dtype=float)
tri_f = np.array([[0, 1, 2]])
d = L._distance(np.array([[0.25, 0.25, 0.1], [2.0, 0.0, 0.0], [-1.0, -1.0, 0.0], [0.5, 0.5, 0.3]]), tri_v, tri_f)
check("the distance to a triangle: above its inside 0.1, beyond a vertex 1, from a corner's far side sqrt 2, above the hypotenuse's middle 0.3",
      np.allclose(d, [0.1, 1.0, 2 ** 0.5, 0.3]), d.tolist())

v, f = sphere(0.05, 4)                                              # 5120 triangles, a 5 cm sphere
nv, nf = L.lighten(v, f, 600)
check("a sphere of 5120 triangles comes out with at most 600", 0 < len(nf) <= 600 < len(f), len(nf))
m = L.measure(v, f, nv, nf)
check("and its copy keeps its bounding box within 3 mm, its surface within 5 mm both ways and its volume within 5 %", L.passes(m), m)
zero = L.measure(v, f, v, f)
check("a mesh measured against itself is zero apart", zero["bbox_m"] == 0 and zero["hausdorff_m"] < 1e-9 and zero["volume"] == 0, zero)
bv_, bf_ = sphere(0.3, 4)                                           # a 60 cm sphere: 160 triangles (the floor) are 12 mm off its surface
cv, cf = L.lighten(bv_, bf_, 40)
coarse = L.measure(bv_, bf_, cv, cf)
check("a copy that is too coarse (a 60 cm sphere at the floor of 160 triangles) is caught: it does not pass", not L.passes(coarse) and len(cf) <= 200, (len(cf), coarse))

out, report = L.lighten_all({"ball": (v, f), "bigball": (sphere(0.12, 4))}, 1000)
check("lighten_all refines each mesh until it passes: both pass, both are lighter than the original", all(L.passes(r) for r in report.values())
      and all(len(out[k][1]) < 5120 for k in out), {k: (len(out[k][1]), report[k]) for k in out})
tight = {"bbox_m": 0.0026, "hausdorff_m": 0.001, "volume": 0.01}
check("the published bounds and the generator's stricter targets are two thresholds: a file at 2.6 mm of box shift is inside the first and outside the second",
      L.passes(tight) and not L.passes(tight, refine=True) and L.REFINE_VOLUME < L.VOLUME and L.REFINE_HAUSDORFF_M < L.HAUSDORFF_M and L.REFINE_BBOX_M < L.BBOX_M)
check("margin: a pass is as far from flipping as its smallest slack, a fail as its largest excess, in units of 0.25 mm and 0.25 % volume",
      abs(L.margin({"bbox_m": 0.0, "hausdorff_m": 0.0, "volume": 0.0375}) - 1.0) < 1e-9 and abs(L.margin({"bbox_m": 0.0, "hausdorff_m": 0.0045, "volume": 0.0}) - 2.0) < 1e-9
      and L.margin({"bbox_m": 0.0, "hausdorff_m": 0.0, "volume": 0.0}) >= 9.9, [L.margin({"bbox_m": 0.0, "hausdorff_m": 0.0, "volume": 0.0375}), L.margin({"bbox_m": 0.0, "hausdorff_m": 0.0045, "volume": 0.0})])
check("lighten_all leaves no knife-edge decision: every file's smallest margin is at least 1, and every file is inside the published bounds",
      all(r["margin"] >= 1 and L.passes(r) for r in report.values()), {k: round(r["margin"], 2) for k, r in report.items()})
box_v = np.array([[x, y, z] for x in (0, .1) for y in (0, .1) for z in (0, .1)], dtype=float)
box_f = np.array([(0, 1, 3), (0, 3, 2), (4, 6, 7), (4, 7, 5), (0, 4, 5), (0, 5, 1), (2, 3, 7), (2, 7, 6), (0, 2, 6), (0, 6, 4), (1, 5, 7), (1, 7, 3)])
bv, bf = L.lighten(box_v, box_f, 5)
check("a box of 12 triangles stays whole (the floor is 160)", len(bf) == 12 and np.array_equal(bv, box_v))
again, _ = L.lighten_all({"ball": (v, f), "bigball": sphere(0.12, 4)}, 1000)
check("the same input gives the same output, vertex for vertex", all(np.array_equal(again[k][0], out[k][0]) and np.array_equal(again[k][1], out[k][1]) for k in out))

print("test_lighten", "FAIL: " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
