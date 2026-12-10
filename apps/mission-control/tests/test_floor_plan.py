"""RFC-0040 step S4: the floor plan converter (runfile.floorplan) and the grid preview, on plans made here with the standard library: the scale from two
points, the origin and +x, a one pixel wall at a cell five times its size, the flood fill and a gap in the wall leaking, the thresholds, the inputs
Pillow reads (grey, RGBA, JPEG, an EXIF turn), each refusal, and that Pillow is imported only when a plan is read.

Runs in Mission Control's environment (the `runfile[maps]` extra): make test-control"""

import io
import math
import subprocess
import sys
import time
import zlib

from common import check, finish
from floorplan_fixture import Canvas, apartment, png, room

from runfile import floorplan
from runfile.floorplan import FloorPlanError, convert


def plan(meta, data, **over):
    kw = dict(scale_from=meta["scale"]["from"], scale_to=meta["scale"]["to"], length_m=meta["scale"]["length_m"], origin=meta["origin"], inside=meta["inside"])
    kw.update(over)
    return convert(data, **kw)


def cell(p, x, y):
    """The state of the cell holding the map-frame point (x, y)."""
    i, j = math.floor((x - p.origin[0]) / p.resolution_m + 1e-9), math.floor((y - p.origin[1]) / p.resolution_m + 1e-9)
    assert 0 <= i < p.width and 0 <= j < p.height, (x, y, p.width, p.height)
    return p.cells[j * p.width + i]


def refuses(fn, *words, code="bad_map"):
    try:
        fn()
    except FloorPlanError as exc:
        return all(w in str(exc) for w in words) and exc.code == code
    return False


# Pillow is not read until a plan is: the navigator's venv and every other library import runfile without it
probe = subprocess.run([sys.executable, "-c", "import sys, runfile.floorplan; print('PIL' in sys.modules)"], capture_output=True, text=True)
check("importing runfile.floorplan does not import Pillow", probe.stdout.strip() == "False", probe.stdout.strip() + probe.stderr)

# --- the room: 3 m x 2 m at 100 px a metre, the origin the wall's south-west corner -----------------------------------------------------------
c, meta = room()
p = plan(meta, c.png())
check("scale from two points: 3 m over 300 px is 1 cm a pixel", abs(p.metres_per_pixel - 0.01) < 1e-9, p.metres_per_pixel)
check("the grid covers the picture at 5 cm: 80 x 60 cells", (p.width, p.height) == (80, 60), (p.width, p.height))
check("its origin is the picture's corner in metres, a cell corner", tuple(p.origin) == (-0.5, -0.5), p.origin)
check("a cell mid-room is free", cell(p, 1.5, 1.0) == ".")
check("the south wall's cells are occupied", cell(p, 1.5, 0.02) == "#" and cell(p, 0.02, 1.0) == "#" and cell(p, 2.98, 1.0) == "#")
check("outside the wall is unknown, not free", cell(p, -0.3, 1.0) == "?" and cell(p, 3.3, 1.0) == "?")
check("the fill stays in: no leak", p.leaks is False)
check("counts add up", p.free + p.occupied + p.unknown == p.width * p.height and p.free > 1000 and p.occupied > 100, (p.free, p.occupied, p.unknown))
check("the free area is the room inside its wall (2.92 m by 1.92 m)", abs(p.free * 0.0025 - 2.92 * 1.92) < 0.25, p.free * 0.0025)
check("the image size is reported", p.image_size == (400, 300))

# +x turned: a point above the origin is +x, so the room lies along -y and the picture is quarter-turned
q = plan(meta, c.png(), x_axis=[50, 150])
check("+x along the image's up turns the map a quarter", abs(q.rotation_rad - 1.5707963) < 1e-6, q.rotation_rad)
check("the image's centre (1.5 m right, 1.0 m up of the origin) is at x 1.0, y -1.5, free", cell(q, 1.0, -1.5) == ".")
check("the bottom wall (right of the origin) lies along x = 0, y from -3 to 0; the left wall along y = 0", cell(q, 0.02, -1.5) == "#" and cell(q, 1.0, -0.02) == "#")
check("the turned map's corner is still a cell corner", all(abs(v / 0.05 - round(v / 0.05)) < 1e-6 for v in q.origin), q.origin)

# --- the scale from any two points, the origin on no cell corner -------------------------------------------------------------------------------
v = plan(meta, c.png(), scale_from=[50, 50], scale_to=[50, 250], length_m=2.0)
check("the scale from two points one above the other: 2 m over 200 px is 1 cm a pixel as well", abs(v.metres_per_pixel - 0.01) < 1e-9 and (v.width, v.height) == (80, 60), (v.metres_per_pixel, v.width, v.height))
d = plan(meta, c.png(), scale_from=[50, 50], scale_to=[350, 250], length_m=math.hypot(3.0, 2.0))
check("... and along a diagonal: the length is the distance between the points", abs(d.metres_per_pixel - 0.01) < 1e-9, d.metres_per_pixel)
off = plan({**meta, "origin": [52, 250]}, c.png())
check("an origin that is not on a cell corner: the grid's corner is the cell corner at or below the picture's (-0.55), so no edge of the picture is cut",
      abs(off.origin[0] + 0.55) < 1e-9 and off.width == 81, (off.origin, off.width))
turned = plan(meta, c.png(), x_axis=[50 + 86.6, 250 - 50])
check("a room turned 30 degrees (+x towards the picture's upper right): its walls whole, the fill inside, no leak", turned.leaks is False and 29.9 < math.degrees(turned.rotation_rad) < 30.1 and turned.free > 1500, (turned.leaks, turned.rotation_rad))
cut = room()
cut[0].rect(346, 100, 350, 140, 255)
check("... a gap in a turned room leaks: the fill meets cells the picture does not cover, inside the grid", plan(cut[1], cut[0].png(), x_axis=[50 + 86.6, 250 - 50]).leaks is True)
gray = room()
gray[0].rect(200, 54, 204, 246, 128)
check("a grey exactly at wall_below is not a wall (the fill goes through it); one level above is", cell(plan(gray[1], gray[0].png(), inside=[100, 150], wall_below=128), 1.52, 1.0) == "."
      and cell(plan(gray[1], gray[0].png(), inside=[100, 150], wall_below=129), 1.52, 1.0) == "#")
diag = Canvas(40, 30)
for i in range(40):
    diag.rect(i, 0, i + 1, 1); diag.rect(i, 29, i + 1, 30)
for j in range(30):
    diag.rect(0, j, 1, j + 1); diag.rect(39, j, 40, j + 1)
for i in range(1, 29):
    diag.rect(i + 5, i, i + 6, i + 1)
pdg = convert(diag.png(), scale_from=[0, 15], scale_to=[40, 15], length_m=2.0, origin=[0, 30], inside=[8, 20])
check("a one cell diagonal wall closes a room: the fill is four connected, so it does not slip through between its cells", cell(pdg, 0.3, 1.2) == "." and cell(pdg, 1.6, 0.2) == "?", (cell(pdg, 0.3, 1.2), cell(pdg, 1.6, 0.2)))

# --- a wall one pixel wide survives a cell five times its size -------------------------------------------------------------------------------
c1, m1 = room()
c1.rect(200, 54, 201, 246)
p1 = plan(m1, c1.png(), inside=[100, 150])
col = [cell(p1, 1.5, y / 100) for y in range(10, 190, 5)]
check("a one pixel wall is a column of occupied cells", set(col) == {"#"}, "".join(col))
check("it divides the room: the fill's side is free, the other unknown", cell(p1, 0.5, 1.0) == "." and cell(p1, 2.5, 1.0) == "?")

# --- a gap in the wall: the fill leaks, said ------------------------------------------------------------------------------------------------
cg, mg = room()
cg.rect(346, 100, 350, 140, 255)
pg = plan(mg, cg.png())
check("a door left out of the outer wall: the fill leaks", pg.leaks is True)
check("the leaked fill is free outside as well", cell(pg, 3.3, 1.0) == "." and pg.free > p.free)

# --- the thresholds ---------------------------------------------------------------------------------------------------------------------------
cd, md = room()
md = {**md, 'inside': [100, 150]}
cd.rect(200, 54, 204, 246, 100)
check("grey 100 is a wall at 128 and splits the room", cell(plan(md, cd.png()), 1.52, 1.0) == "#")
check("grey 100 is not a wall at 50", cell(plan(md, cd.png(), wall_below=50), 1.52, 1.0) == ".")
check("a wall_below of 0 or 300 is refused", refuses(lambda: plan(md, cd.png(), wall_below=0), "wall_below") and refuses(lambda: plan(md, cd.png(), wall_below=300), "wall_below"))

# --- the inputs Pillow reads ------------------------------------------------------------------------------------------------------------------
cr, mr = room()
pr = plan(mr, cr.rgba_png())
check("an RGBA plan with a transparent paper reads as walls on white", cell(pr, 1.5, 1.0) == "." and cell(pr, 1.5, 0.02) == "#" and not pr.leaks)
check("... and as the opaque one does (the transparent pixels are black: read without the alpha they would be walls)", pr.cells == p.cells)
from PIL import Image  # noqa: E402

buf = io.BytesIO()
Image.open(io.BytesIO(c.png())).convert("RGB").save(buf, "JPEG", quality=90)
pj = plan(meta, buf.getvalue())
check("a JPEG plan: the room and its wall", cell(pj, 1.5, 1.0) == "." and cell(pj, 1.5, 0.02) == "#" and not pj.leaks)
buf = io.BytesIO()
Image.open(io.BytesIO(c.png())).convert("P").save(buf, "PNG")
check("a palette PNG reads the same", plan(meta, buf.getvalue()).cells == p.cells)
tall, tmeta = Canvas(300, 400), None
tall.rect(20, 20, 280, 24)
tall.rect(20, 376, 280, 380)
tall.rect(20, 20, 24, 380)
tall.rect(276, 20, 280, 380)
buf = io.BytesIO()
turned = Image.open(io.BytesIO(tall.png())).transpose(Image.Transpose.ROTATE_90)       # 400 x 300 stored; the EXIF turns it back to 300 x 400
exif = Image.Exif()
exif[0x0112] = 8
turned.save(buf, "JPEG", exif=exif.tobytes(), quality=95)
pe = convert(buf.getvalue(), scale_from=[20, 100], scale_to=[280, 100], length_m=2.6, origin=[20, 380], inside=[150, 200])
check("an EXIF turn is applied: the picture is the 300 x 400 the browser shows", pe.image_size == (300, 400), pe.image_size)
check("... and the plan is the room, no leak", cell(pe, 1.3, 1.8) == "." and cell(pe, 1.3, 0.02) == "#" and not pe.leaks, pe.leaks)

# --- the apartment, as the acceptance imports it ----------------------------------------------------------------------------------------------
data, am = apartment()
t0 = time.time()
pa = plan(am, data)
dt = time.time() - t0
check("the apartment at 5 cm: 160 x 120 cells inside its paper margin", pa.width == 184 and pa.height == 144, (pa.width, pa.height))
check("its origin is the outer wall's south-west corner, a cell corner, minus the margin", tuple(pa.origin) == (-0.6, -0.6), pa.origin)
check("no leak: the apartment's outer wall is whole", pa.leaks is False)
def at(x, y):
    """The cell at a point of the scene's frame: the map's origin is the outer wall's corner (-4, -3), so the map frame is the scene's shifted by (4, 3)."""
    return cell(pa, x + 4.0, y + 3.0)


check("the corridor is free; the outer south wall and the kitchen's wall (y 0.5) are occupied", at(-0.25, -2.0) == "." and at(0.0, -3.0) == "#" and at(-3.5, 0.5) == "#")
check("the bedroom's wall (y 1.0) is occupied where the scene has it, free in its door gap west of x 0.5", at(2.25, 1.0) == "#" and at(0.0, 1.0) == ".")
check("a door gap in the wall at x 0.5 (between wC_m2 ending y 1.4 and wC_n from 2.2) is free", at(0.5, 1.8) == ".")
check("the stairs' block is occupied", at(-0.2, -1.0) == "#")
check("furniture is not on a plan: the sofa's cell is free", at(-3.78, -0.95) == ".")
check("the conversion of the apartment is quick (under 5 s)", dt < 5, f"{dt:.2f} s")
leaky, lm = apartment(gap_south=True)
check("the apartment with a metre of its south wall missing leaks", plan(lm, leaky).leaks is True)

# --- refusals ---------------------------------------------------------------------------------------------------------------------------------
check("two equal scale points", refuses(lambda: plan(meta, c.png(), scale_to=meta["scale"]["from"]), "scale points"))
check("a length of zero, negative, NaN", all(refuses(lambda v=v: plan(meta, c.png(), length_m=v), "length_m") for v in (0, -3, float("nan"))))
check("a point outside the image", refuses(lambda: plan(meta, c.png(), origin=[500, 10]), "origin", "outside the image"))
check("a point that is not [u, v]", refuses(lambda: plan(meta, c.png(), inside=[1, 2, 3]), "inside"))
check("the seed on a wall", refuses(lambda: plan(meta, c.png(), inside=[52, 150]), "on a wall"))
check("not an image", refuses(lambda: plan(meta, b"%PDF-1.4 not a picture"), "not an image"))
check("a truncated PNG", refuses(lambda: plan(meta, c.png()[:80]), "not an image"))
check("too many pixels", refuses(lambda: plan(meta, c.png(), max_pixels=1000), "pixels"))
check("a map of more cells than the cap", refuses(lambda: plan(meta, c.png(), max_side=40), "80 x 60 cells", "over 40"))
check("a cell outside 0.005 to 1 m", refuses(lambda: plan(meta, c.png(), resolution_m=0.001), "resolution_m"))
check("an x_axis on the origin", refuses(lambda: plan(meta, c.png(), x_axis=meta["origin"]), "x_axis"))
check("an x_axis outside the image", refuses(lambda: plan(meta, c.png(), x_axis=[900, 150]), "x_axis", "outside the image"))
blank = Canvas(100, 100)
check("a blank sheet has no wall: the fill covers all of it and leaks", convert(blank.png(), scale_from=[0, 50], scale_to=[100, 50], length_m=1.0, origin=[0, 100], inside=[50, 50]).leaks is True)

# Pillow missing is a refusal that names the extra, not a traceback
saved = sys.modules.get("PIL")
sys.modules["PIL"] = None
try:
    check("no Pillow: a refusal naming runfile[maps]", refuses(lambda: plan(meta, c.png()), "runfile[maps]", code="no_image_reader"))
finally:
    if saved is not None:
        sys.modules["PIL"] = saved
    else:
        del sys.modules["PIL"]

# a plan far finer than the cell (1 mm a pixel, 5 cm cells) is reduced first and a thin line still stands
fine = Canvas(1600, 1200)
fine.rect(0, 0, 1600, 4)
fine.rect(0, 1196, 1600, 1200)
fine.rect(0, 0, 4, 1200)
fine.rect(1596, 0, 1600, 1200)
fine.rect(812, 4, 813, 1196)
pf = convert(fine.png(), scale_from=[0, 600], scale_to=[1600, 600], length_m=1.6, origin=[0, 1200], inside=[400, 600])
check("a 1 mm pixel plan: 32 x 24 cells, its one pixel divider a wall column", (pf.width, pf.height) == (32, 24) and cell(pf, 0.82, 0.6) == "#" and cell(pf, 0.4, 0.6) == "." and cell(pf, 1.2, 0.6) == "?", (pf.width, pf.height))

# --- the preview ------------------------------------------------------------------------------------------------------------------------------
data_png = floorplan.preview_png(p.cells, p.width, p.height)
im = Image.open(io.BytesIO(data_png))
check("the preview is a PNG of the grid's size", im.format == "PNG" and im.size == (p.width, p.height) and im.mode == "L", (im.format, im.size, im.mode))
px = im.load()
check("its centre is free (light) and the margin round the room unknown (neither)", px[40, 30] > 200 and 100 <= px[0, 0] <= 200)
small = Image.open(io.BytesIO(floorplan.preview_png("#.?#", 2, 2))).load()      # cells row 0 (the lowest y) is "#.", row 1 is "?#"
dark, light, mid = (lambda v: v < 100), (lambda v: v > 200), (lambda v: 100 <= v <= 200)
check("the first row of the image is the highest y: the cells' last row ('?#') on top, their first row ('#.') at the bottom; occupied dark, free light, unknown between",
      mid(small[0, 0]) and dark(small[1, 0]) and dark(small[0, 1]) and light(small[1, 1]), (small[0, 0], small[1, 0], small[0, 1], small[1, 1]))
check("zlib reads it whole", zlib.decompress(data_png[data_png.index(b"IDAT") + 4:data_png.index(b"IEND") - 8]) is not None)
try:
    floorplan.preview_png("..", 3, 3)
    check("a grid of the wrong length is refused", False)
except ValueError as exc:
    check("a grid of the wrong length is refused", "needs 9 cells" in str(exc))

finish("test_floor_plan")
