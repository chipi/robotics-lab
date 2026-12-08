"""A small software renderer for the LDraw models of robots/ (numpy + stdlib, no new dependencies): flat shading, a z-buffer.
Run with apps/nxt-web/.venv/bin/python:
    render.py <model.ldr> <out.png> [--az DEG] [--el DEG] [--size W H] [--zoom K] [--hide REGEX] [--only REGEX] [--keep LO-HI]... [--label N:REGEX[@LINE][+DX,DY]]...
The camera is in the robot's frame: azimuth 0 looks at the robot from its front (forward is -z of LDraw), positive azimuth moves the
camera to the robot's left; elevation is above the horizon. `--hide`/`--only` filter parts by file name, `--keep 36-42` (repeatable) keeps only parts at those lines of the model file. `--label 3:95652@39` puts a numbered marker on the part whose file matches the regex (and which
stands at that line of the model file, if given); +DX,DY moves the marker that many pixels from the part, with a line back to it; the numbers are explained in the README."""
import argparse
import math
import re
import struct
import sys
import zlib
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "robots" / "ldraw"))
import from_ldraw as fl  # noqa: E402


def png(path, rgb):
    h, w, _ = rgb.shape
    raw = b"".join(b"\x00" + rgb[y].tobytes() for y in range(h))
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    Path(path).write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                           + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


FONT = {"0": "111101101101111", "1": "010110010010111", "2": "111001111100111", "3": "111001111001111", "4": "101101111001001",
        "5": "111100111001111", "6": "111100111101111", "7": "111001001010010", "8": "111101111101111", "9": "111101111001111"}


def marker(img, cx, cy, text, scale=3):
    h, w, _ = img.shape
    rad = 8 * scale // 2 + 4
    yy, xx = np.ogrid[:h, :w]
    img[(xx - cx) ** 2 + (yy - cy) ** 2 <= rad * rad] = (200, 30, 30)
    x0 = cx - (len(text) * 4 * scale - scale) // 2
    for k, ch in enumerate(text):
        for r in range(5):
            for c in range(3):
                if FONT[ch][r * 3 + c] == "1":
                    y, x = cy - 5 * scale // 2 + r * scale, x0 + k * 4 * scale + c * scale
                    img[max(0, y):max(0, y + scale), max(0, x):max(0, x + scale)] = (255, 255, 255)


def triangles(model, hide=None, only=None, studs=True, labels=None, keep=None):
    lib = fl.Library(fl.DEFAULT_LIBRARY)
    src = fl.Source(Path(model), lib, None, "low")
    src.missing = set()
    memo, out = {}, []
    spots = []
    for inst in fl.walk(src):
        if hide and re.search(hide, inst.file):
            continue
        if only and not re.search(only, inst.file):
            continue
        if keep and not any(lo <= inst.path[0][1] <= hi for lo, hi in keep):
            continue
        det = fl.det3(inst.matrix) < 0
        first = len(out)
        for c, (a, b, cc) in fl.flatten(src, inst.file, memo, studs):
            a, b, cc = fl.apply(inst.matrix, a), fl.apply(inst.matrix, b), fl.apply(inst.matrix, cc)
            col = inst.colour if c == 16 else c
            out.append((col, (a, cc, b) if det else (a, b, cc)))
        for num, rx, line, off in labels or []:
            if re.search(rx, inst.file) and (line is None or inst.path[-1][1] == line) and out[first:]:
                pts = np.array([q for _, t in out[first:] for q in t])
                spots.append((num, (pts.min(0) + pts.max(0)) / 2, off))
    return out, lib, src.missing, spots


def render(tris, lib, az, el, size=(900, 700), zoom=1.0, spots=()):
    pts = np.array([t for _, t in tris], dtype=float)            # n,3,3 in LDraw
    cols = np.array([lib.rgba(c)[:3] for c, _ in tris])
    # robot frame (x fwd, y left, z up) from LDraw: x = -z, y = x, z = -y
    r = np.stack([-pts[..., 2], pts[..., 0], -pts[..., 1]], -1)
    a, e = math.radians(az), math.radians(el)
    # camera direction (from the scene to the camera), azimuth about z from +x (the front)
    cam = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
    right = np.array([-math.sin(a), math.cos(a), 0.0])           # screen right
    up = np.cross(cam, right)
    centre = (r.reshape(-1, 3).min(0) + r.reshape(-1, 3).max(0)) / 2
    q = r - centre
    sx, sy, sd = q @ right, q @ up, q @ cam
    scale = zoom * 0.9 * min(size) / max(np.ptp(sx), np.ptp(sy))
    px = sx * scale + size[0] / 2
    py = -sy * scale + size[1] / 2
    n = np.cross(q[:, 1] - q[:, 0], q[:, 2] - q[:, 0])           # robot-frame normal; triangles are wound CCW from outside
    ln = np.linalg.norm(n, axis=1)
    n = n / np.where(ln == 0, 1, ln)[:, None]
    light = np.array([0.35, 0.3, 0.9]) @ np.eye(3)
    light = light / np.linalg.norm(light)
    lam = np.abs(n @ cam) * 0.35 + np.clip(n @ light, 0, 1) * 0.35 + 0.3
    img = np.full((size[1], size[0], 3), 255, np.uint8)
    zb = np.full((size[1], size[0]), -1e18)
    for i in range(len(px)):
        if ln[i] == 0 or n[i] @ cam < -0.02:                      # back-facing (a part's inside) is culled
            continue
        x0, x1 = int(max(0, math.floor(px[i].min()))), int(min(size[0] - 1, math.ceil(px[i].max())))
        y0, y1 = int(max(0, math.floor(py[i].min()))), int(min(size[1] - 1, math.ceil(py[i].max())))
        if x1 < x0 or y1 < y0:
            continue
        xs, ys = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        ax, ay, bx, by, cx, cy = px[i, 0], py[i, 0], px[i, 1], py[i, 1], px[i, 2], py[i, 2]
        den = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(den) < 1e-9:
            continue
        w0 = ((by - cy) * (xs - cx) + (cx - bx) * (ys - cy)) / den
        w1 = ((cy - ay) * (xs - cx) + (ax - cx) * (ys - cy)) / den
        w2 = 1 - w0 - w1
        m = (w0 >= -1e-6) & (w1 >= -1e-6) & (w2 >= -1e-6)
        if not m.any():
            continue
        z = w0 * sd[i, 0] + w1 * sd[i, 1] + w2 * sd[i, 2]
        sub = zb[y0:y1 + 1, x0:x1 + 1]
        upd = m & (z > sub)
        sub[upd] = z[upd]
        img[y0:y1 + 1, x0:x1 + 1][upd] = np.clip(cols[i] * lam[i] * 255, 0, 255).astype(np.uint8)
    for num, pt, off in spots:
        r_ = np.array([-pt[2], pt[0], -pt[1]]) - centre
        x, y = int(r_ @ right * scale + size[0] / 2), int(-(r_ @ up) * scale + size[1] / 2)
        for t in np.linspace(0, 1, 60):
            img[int(y + off[1] * t) - 1:int(y + off[1] * t) + 1, int(x + off[0] * t) - 1:int(x + off[0] * t) + 1] = (200, 30, 30)
        marker(img, x + off[0], y + off[1], str(num))
    return img


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("model")
    ap.add_argument("out")
    ap.add_argument("--az", type=float, default=35)
    ap.add_argument("--el", type=float, default=28)
    ap.add_argument("--size", type=int, nargs=2, default=(900, 700))
    ap.add_argument("--zoom", type=float, default=1.0)
    ap.add_argument("--hide")
    ap.add_argument("--only")
    ap.add_argument("--nostuds", action="store_true")
    ap.add_argument("--label", action="append", default=[])
    ap.add_argument("--keep", action="append", default=[])
    a = ap.parse_args()
    labels = []
    for spec in a.label:
        num, rest = spec.split(":", 1)
        rest, _, off = rest.partition("+")
        rx, _, line = rest.partition("@")
        labels.append((num, rx, int(line) if line else None, tuple(int(v) for v in off.split(",")) if off else (0, 0)))
    keep = [tuple(int(v) for v in k.split("-")) if "-" in k else (int(k), int(k)) for k in a.keep]
    tris, lib, missing, spots = triangles(a.model, a.hide, a.only, not a.nostuds, labels, keep)
    if missing:
        print("missing parts:", sorted(missing))
    png(a.out, render(tris, lib, a.az, a.el, tuple(a.size), a.zoom, spots))
    print(f"{a.out}: {len(tris)} triangles")
