"""A floor plan image to the core's grid (RFC-0040 section 3.2.2, step S4), for Mission Control's import.

    plan = floorplan.convert(image_bytes, scale_from=(u, v), scale_to=(u, v), length_m=8.0, origin=(u, v), inside=(u, v))
    plan.cells, plan.width, plan.height, plan.resolution_m, plan.origin     # the core's layout: gridfile.encode writes it as the stored pair
    floorplan.preview_png(plan.cells, plan.width, plan.height)              # PNG bytes, the first row the top

An image has no scale and no origin, so the operator gives both: two points on the image and the distance between them, a point that is the
map's origin and (optionally) a point along +x, and a point inside the flat. Points are the image's own pixels (u right, v down, the pixel
(0, 0) the top left corner of the top left pixel), after the camera's EXIF turn: what a browser shows. Pillow reads the image and is imported
inside `convert` (the `runfile[maps]` extra, Mission Control's only: the navigator never carries it); `preview_png` is the standard library.

A wall is a pixel darker than `wall_below` after transparency is flattened onto white. Each cell of the output looks at the source at
`ceil(cell / pixel)` samples a side and is a wall when any sample is, so a one-pixel line survives a 5 cm cell; a cell with no image under
it (more than half) is unknown. The free space is a flood fill, four-connected, from the cell of `inside` through cells that are not wall and
have an image under them: whatever else is not wall (outside the building, shut-off rooms) is unknown, not free. `leaks` says the fill reached
the image's edge, which only a gap in the outer wall lets it do."""

from __future__ import annotations

import io
import math
import struct
import zlib
from dataclasses import dataclass

MAX_PIXELS = 40_000_000       # of the image, before it is decoded
MAX_SIDE_CELLS = 1500         # of the output (the fill is Python: 1500 x 1500 is a few seconds)
MAX_SAMPLE = 8                # samples a side per cell before the source is reduced first
DEFAULT_CELL_M = 0.05
DEFAULT_WALL_BELOW = 128


class FloorPlanError(ValueError):
    """The plan is not one this converter takes, said with the rule; `code` is `bad_map` or `no_image_reader` (Pillow is not installed)."""

    def __init__(self, message: str, code: str = "bad_map"):
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class FloorPlan:
    cells: str                  # width * height of "#", ".", "?": row-major from the lowest y, the core's grid
    width: int
    height: int
    resolution_m: float
    origin: tuple               # (x, y) of the lower-left cell's corner in the map frame, metres
    metres_per_pixel: float
    rotation_rad: float         # of +x against the image's right
    image_size: tuple           # (width, height) after the EXIF turn
    image_format: str           # as Pillow names it before the turn: PNG, JPEG, ...
    free: int
    occupied: int
    unknown: int
    leaks: bool


def _pillow():
    try:
        from PIL import Image, ImageOps
    except ImportError:
        raise FloorPlanError("reading a floor plan image needs Pillow, the `runfile[maps]` extra (Mission Control installs it)", "no_image_reader") from None
    return Image, ImageOps


def _point(value, name: str) -> tuple:
    if (not isinstance(value, (list, tuple)) or len(value) != 2 or any(isinstance(c, bool) or not isinstance(c, (int, float)) or not math.isfinite(c)
                                                                      for c in value)):
        raise FloorPlanError(f"{name} is a point on the image: [u, v], pixels from its top left corner")
    return float(value[0]), float(value[1])


def _decode(data: bytes, max_pixels: int):
    """(the image as an 8-bit grey picture with transparency on white, turned as its EXIF says; its format name)."""
    Image, ImageOps = _pillow()
    try:
        im = Image.open(io.BytesIO(data))
        if im.width * im.height > max_pixels:
            raise FloorPlanError(f"the image is {im.width} x {im.height} pixels: over {max_pixels // 1_000_000} million, the most this takes")
        fmt = im.format or ""
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA") or "transparency" in im.info or im.mode == "PA":
            rgba = im.convert("RGBA")
            flat = Image.new("RGBA", rgba.size, (255, 255, 255, 255))
            flat.alpha_composite(rgba)
            im = flat
        return im.convert("L"), fmt
    except FloorPlanError:
        raise
    except Image.DecompressionBombError:
        raise FloorPlanError("the image is far larger than this takes") from None
    except (OSError, ValueError, SyntaxError) as exc:       # PIL.UnidentifiedImageError is an OSError; a truncated file is an OSError
        raise FloorPlanError(f"this is not an image Pillow reads ({type(exc).__name__}: {str(exc)[:120]})") from None


def convert(data: bytes, *, scale_from, scale_to, length_m, origin, inside, x_axis=None, resolution_m: float = DEFAULT_CELL_M,
            wall_below: int = DEFAULT_WALL_BELOW, max_pixels: int = MAX_PIXELS, max_side: int = MAX_SIDE_CELLS) -> FloorPlan:
    p1, p2, o, seed = _point(scale_from, "scale.from"), _point(scale_to, "scale.to"), _point(origin, "origin"), _point(inside, "inside")
    if isinstance(length_m, bool) or not isinstance(length_m, (int, float)) or not math.isfinite(length_m) or length_m <= 0:
        raise FloorPlanError("scale.length_m is the distance between the two scale points, in metres, above zero")
    if isinstance(resolution_m, bool) or not isinstance(resolution_m, (int, float)) or not 0.005 <= resolution_m <= 1.0:
        raise FloorPlanError("resolution_m is the planner's cell, 0.005 to 1 metre (0.05 for the duck and the LEGO robots)")
    if isinstance(wall_below, bool) or not isinstance(wall_below, int) or not 1 <= wall_below <= 255:
        raise FloorPlanError("wall_below is a grey level, 1 to 255: darker pixels are wall")
    span = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
    if span < 1.0:
        raise FloorPlanError("the two scale points are less than a pixel apart: choose the two ends of a length you know")
    gray, fmt = _decode(data, max_pixels)
    W, H = iw, ih = gray.size
    for name, (u, v) in (("scale.from", p1), ("scale.to", p2), ("origin", o), ("inside", seed)):
        if not (0 <= u <= W and 0 <= v <= H):
            raise FloorPlanError(f"{name} is at ({u:g}, {v:g}), outside the image ({W} x {H})")
    if x_axis is None:
        theta = 0.0
    else:
        d = _point(x_axis, "x_axis")
        if not (0 <= d[0] <= W and 0 <= d[1] <= H):
            raise FloorPlanError(f"x_axis is at ({d[0]:g}, {d[1]:g}), outside the image ({W} x {H})")
        if math.hypot(d[0] - o[0], d[1] - o[1]) < 1.0:
            raise FloorPlanError("x_axis is less than a pixel from the origin: choose a point along +x, away from it")
        theta = math.atan2(-(d[1] - o[1]), d[0] - o[0])
    s = s0 = length_m / span                    # metres per pixel
    k = max(1, int(resolution_m / s / (MAX_SAMPLE / 2)))       # a plan far finer than the cell is reduced first, any-wall, so a thin line is not skipped
    if k > 1:
        Image, _ = _pillow()
        wall = gray.point([255 if i < wall_below else 0 for i in range(256)]).reduce(k).point([0] + [255] * 255)
        cover = Image.new("L", gray.size, 255).reduce(k)
        o, seed, s, W, H = (o[0] / k, o[1] / k), (seed[0] / k, seed[1] / k), s * k, wall.width, wall.height
    else:
        Image, _ = _pillow()
        wall = gray.point([255 if i < wall_below else 0 for i in range(256)])
        cover = Image.new("L", gray.size, 255)
    c, sn = math.cos(theta), math.sin(theta)
    corners = [((u - o[0]) * s, -(v - o[1]) * s) for u, v in ((0, 0), (iw / k, 0), (0, ih / k), (iw / k, ih / k))]
    xs = [dx * c + dy * sn for dx, dy in corners]
    ys = [-dx * sn + dy * c for dx, dy in corners]
    r = float(resolution_m)
    ox, oy = round(math.floor(min(xs) / r + 1e-9) * r, 9), round(math.floor(min(ys) / r + 1e-9) * r, 9)
    nx, ny = math.ceil((max(xs) - ox) / r - 1e-9), math.ceil((max(ys) - oy) / r - 1e-9)
    if nx > max_side or ny > max_side:
        raise FloorPlanError(f"this scale and cell make a map of {nx} x {ny} cells: over {max_side} a side. Check the length you gave, or take a larger cell")
    q = max(1, math.ceil(r / s - 1e-9))
    h = r / q
    y0 = oy + ny * r
    coef = (h * c / s, h * sn / s, o[0] + (ox * c - y0 * sn) / s, -h * sn / s, h * c / s, o[1] - (ox * sn + y0 * c) / s)
    size = (nx * q, ny * q)
    wall_c = wall.transform(size, Image.Transform.AFFINE, coef, Image.Resampling.NEAREST, fillcolor=0)
    cover_c = cover.transform(size, Image.Transform.AFFINE, coef, Image.Resampling.NEAREST, fillcolor=0)
    if q > 1:
        wall_c, cover_c = wall_c.reduce(q), cover_c.reduce(q)
    wall_b, cover_b = wall_c.tobytes(), cover_c.tobytes()
    WALL, NOIMG = 1, 2
    n = nx * ny
    both = int.from_bytes(wall_b.translate(WALL_LUT), "big") | int.from_bytes(cover_b.translate(NOCOVER_LUT), "big")
    state = bytearray(both.to_bytes(n, "big").translate(WALL_WINS_LUT))
    dx, dy = (seed[0] - o[0]) * s, -(seed[1] - o[1]) * s
    sx, sy = dx * c + dy * sn, -dx * sn + dy * c
    ci, cj = math.floor((sx - ox) / r), math.floor((y0 - sy) / r)
    if not (0 <= ci < nx and 0 <= cj < ny) or state[cj * nx + ci] == NOIMG:
        raise FloorPlanError("the point marked inside the flat is not on the image")
    if state[cj * nx + ci] == WALL:
        raise FloorPlanError("the point marked inside the flat is on a wall: mark a point in the middle of a room")
    FREE = 3
    state[cj * nx + ci] = FREE
    stack, leaks, free = [cj * nx + ci], False, 1
    while stack:
        i = stack.pop()
        x, y = i % nx, i // nx
        for nb, ok in ((i - 1, x > 0), (i + 1, x < nx - 1), (i - nx, y > 0), (i + nx, y < ny - 1)):
            if not ok:
                leaks = True
            elif state[nb] == 0:
                state[nb] = FREE
                free += 1
                stack.append(nb)
            elif state[nb] == NOIMG:
                leaks = True
    occupied = state.count(WALL)
    rows = bytes(state).translate(bytes(ord(ch) for ch in "?#?.") + bytes(252))
    lines = [rows[j * nx:(j + 1) * nx].decode("ascii") for j in range(ny)]
    return FloorPlan("".join(reversed(lines)), nx, ny, r, (ox, oy), s0, theta, (iw, ih), fmt,
                     free, occupied, nx * ny - free - occupied, leaks)


WALL_LUT = bytes([0] + [1] * 255)
NOCOVER_LUT = bytes([2] * 128 + [0] * 128)
WALL_WINS_LUT = bytes([0, 1, 2, 1]) + bytes(252)
SHADES = {"#": 40, ".": 250, "?": 150}


def preview_png(cells: str, width: int, height: int) -> bytes:
    """A grid as an 8-bit grey PNG (occupied dark, free near white, unknown mid grey), the first row the top (the highest y). Standard library."""
    if len(cells) != width * height or width < 1 or height < 1:
        raise ValueError(f"{width} x {height} needs {width * height} cells, not {len(cells)}")
    table = bytes(SHADES.get(chr(i), 150) for i in range(256))
    raw = b"".join(b"\0" + cells[r * width:(r + 1) * width].encode("ascii").translate(table) for r in reversed(range(height)))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b"")
