"""Floor plan images for the tests, made with the standard library alone (a page test runs where Pillow is not installed): a PNG writer, a canvas
of grey pixels, a rectangular room, and the simulated apartment drawn from its scene file the way a plan shows it (walls and the stairs, no furniture)."""

import json
import struct
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]


def png(width: int, height: int, rows, mode: str = "L") -> bytes:
    """An 8-bit PNG: `rows` a list of `height` byte rows (`width` bytes, or four per pixel for mode "RGBA")."""
    kind, per = {"L": (0, 1), "RGBA": (6, 4)}[mode]
    raw = b"".join(b"\0" + bytes(r) for r in rows)
    assert len(raw) == height * (1 + width * per)

    def chunk(tag: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + tag + body + struct.pack(">I", zlib.crc32(tag + body))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, kind, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b"")


class Canvas:
    def __init__(self, width: int, height: int, fill: int = 255):
        self.w, self.h = width, height
        self.px = [bytearray([fill]) * width for _ in range(height)]

    def rect(self, u0: float, v0: float, u1: float, v1: float, value: int = 0) -> None:
        for v in range(max(0, round(min(v0, v1))), min(self.h, round(max(v0, v1)))):
            for u in range(max(0, round(min(u0, u1))), min(self.w, round(max(u0, u1)))):
                self.px[v][u] = value

    def png(self) -> bytes:
        return png(self.w, self.h, self.px)

    def rgba_png(self, transparent_above: int = 200) -> bytes:
        """The same drawing with the paper transparent and the ink opaque: what a plan exported with no background looks like (the transparent pixels are
        black, as a drawing program leaves them: read without the alpha they are walls)."""
        rows = [bytes(b for g in r for b in ((0, 0, 0, 0) if g > transparent_above else (g, g, g, 255))) for r in self.px]
        return png(self.w, self.h, rows, "RGBA")


def room(w: int = 400, h: int = 300, ppm: int = 100, wall_px: int = 4) -> tuple:
    """A 3 m by 2 m room at `ppm` pixels a metre in a w x h picture: the wall's outer corner at (50, 250) is the origin, (50, 150) and (350, 150)
    are the ends of a 3 m length (the room's width). Returns (Canvas, meta)."""
    c = Canvas(w, h)
    x0, x1, y0, y1 = 50, 50 + 3 * ppm, 250 - 2 * ppm, 250
    c.rect(x0, y0, x1, y0 + wall_px)
    c.rect(x0, y1 - wall_px, x1, y1)
    c.rect(x0, y0, x0 + wall_px, y1)
    c.rect(x1 - wall_px, y0, x1, y1)
    return c, {"scale": {"from": [x0, 150], "to": [x1, 150], "length_m": 3.0}, "origin": [x0, y1], "inside": [200, 150], "box": (x0, y0, x1, y1)}


def apartment(ppm: int = 100, margin: int = 60, gap_south: bool = False) -> tuple:
    """The apartment of scenes/apartment/scene.json as a floor plan: every box 1.5 m or taller is a wall (furniture is left off, as a plan leaves it
    off), the stairs' drop is drawn as a filled block, a metre is `ppm` pixels, `margin` pixels of paper round the bounds. With `gap_south` a metre of
    the south wall is missing. Returns (png bytes, meta): `scale` the south wall's two ends (8 m), `origin` the south-west corner of the outer wall
    in the image, `inside` a point in the corridor, `corner_world` where that corner is in the scene's frame."""
    scene = json.loads((ROOT / "scenes" / "apartment" / "scene.json").read_text())
    xmin, xmax, ymin, ymax = scene["bounds"]
    c = Canvas(round((xmax - xmin) * ppm) + 2 * margin, round((ymax - ymin) * ppm) + 2 * margin)

    def uv(x, y):
        return margin + (x - xmin) * ppm, margin + (ymax - y) * ppm

    for b in scene["boxes"]:
        if b["z1"] >= 1.5:
            (u0, v0), (u1, v1) = uv(b["cx"] - b["hx"], b["cy"] + b["hy"]), uv(b["cx"] + b["hx"], b["cy"] - b["hy"])
            c.rect(u0, v0, u1, v1)
    for hz in scene["hazards"]:
        (u0, v0), (u1, v1) = uv(hz["x0"], hz["y1"]), uv(hz["x1"], hz["y0"])
        c.rect(u0, v0, u1, v1, 0)
    if gap_south:
        (u0, v0), (u1, v1) = uv(1.0, -2.9), uv(2.0, -3.1)
        c.rect(u0, v0, u1, v1, 255)
    sw, se = uv(xmin, ymin), uv(xmax, ymin)
    return c.png(), {"width": c.w, "height": c.h, "ppm": ppm, "scale": {"from": list(sw), "to": list(se), "length_m": xmax - xmin}, "origin": list(sw),
                     "inside": list(uv(-0.25, 0.0)), "corner_world": (xmin, ymin), "uv": uv, "scene": scene}
