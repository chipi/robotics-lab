"""The occupancy grid file reader (RFC-0040 section 3.2, step S1; runfile/gridfile.py): a ROS map_server PGM + YAML pair read to the core's
grid characters, on fixture maps written here. The pixel to state rule with its thresholds (strict at the threshold), `negate`, the first
row being the top, a non-255 maxval, the YAML subset (comments, quotes, a list) and each thing outside it refused naming the key or the
line, the PGM's refusals (P2, a short body, 16 bits), the pair's sha256 (the bytes parsed are the bytes hashed; a mismatch refused naming both),
and a missing file. Standard library only, no robot's package.
Run: cd libs/runfile && uv run python tests/test_gridfile.py"""

import atexit
import hashlib
import shutil
import tempfile
from pathlib import Path

from helpers import Checks
from runfile import gridfile
from runfile.gridfile import GridFileError

check = Checks("GRID FILE")
tmp = Path(tempfile.mkdtemp(prefix="gridfile-"))
atexit.register(shutil.rmtree, tmp, True)

YAML = """image: m.pgm
resolution: 0.05
origin: [-0.1, 0.2, 0.0]
negate: 0
occupied_thresh: 0.65
free_thresh: 0.196
"""


def pgm(rows, maxval=255, comment=False) -> bytes:
    h = len(rows)
    w = len(rows[0])
    head = f"P5\n{'# made by a test' + chr(10) if comment else ''}{w} {h}\n{maxval}\n".encode()
    return head + bytes(v for r in rows for v in r)


_n = [0]


def write(rows=None, yaml=YAML, body=None, name=None) -> Path:
    """A folder with m.pgm and the yaml, the path of the yaml."""
    _n[0] += 1
    d = tmp / (name or f"m{_n[0]}")
    d.mkdir()
    (d / "m.pgm").write_bytes(body if body is not None else pgm(rows if rows is not None else ROWS))
    (d / "m.yaml").write_text(yaml)
    return d / "m.yaml"


def refused(why, fn):
    try:
        fn()
    except GridFileError as e:
        return why in str(e), str(e)
    return False, "no error"


# top row first, as an image: occupied, free, unknown, a mid grey
ROWS = [[0, 254, 205, 128],
        [254, 254, 0, 0],
        [205, 205, 254, 254]]
g = gridfile.read(write())
check("the grid is the image's size and its first row is the top: the cells run from the lowest y, so the image's last row comes first",
      (g.width, g.height) == (4, 3) and g.cells == "??.." + "..##" + "#.??", g.cells)
check("the pixel states: 0 occupied, 254 free (0.004), 205 unknown (0.1961 is not under free_thresh 0.196: map_saver's own), the grey 128 (0.498) unknown",
      g.cells[8:] == "#.??" and g.cells[4:8] == "..##", g.cells)
check("the file's resolution, origin and thresholds are carried; negate is off", (g.resolution_m, g.origin, g.occupied_thresh, g.free_thresh, g.negate) == (0.05, (-0.1, 0.2), 0.65, 0.196, False))

on = gridfile.read(write(yaml=YAML.replace("negate: 0", "negate: 1")))
check("negate swaps what dark means: the occupied pixel is now free, the free pixel and the 205 occupied (0.996, 0.804), the grey (0.502) still between",
      on.cells[8:] == ".##?" and on.negate is True, on.cells)

for label, occ, free, want in (("0.4 / 0.196: the grey (0.498) is over the occupied threshold", 0.4, 0.196, "#"),
                               ("0.65 / 0.6: the grey is under the free threshold", 0.65, 0.6, "."),
                               ("0.65 / 0.196: the grey is between", 0.65, 0.196, "?")):
    t = gridfile.read(write(yaml=YAML.replace("0.65", str(occ)).replace("0.196", str(free))))
    check(f"thresholds {label}", t.cells[8:][3] == want, t.cells)
exact = gridfile.read(write(rows=[[0, 255]], yaml=YAML.replace("0.65", "1.0").replace("0.196", "0.0")))
check("a pixel exactly at a threshold is neither: occupied needs more than occupied_thresh, free less than free_thresh (1.0 and 0.0 here)", exact.cells == "??", exact.cells)

low = gridfile.read(write(body=pgm([[0, 15, 8]], maxval=15), yaml=YAML))
check("a maxval under 255 is scaled by it: 0 occupied, 15 free, 8 (0.467) unknown", low.cells == "#.?", low.cells)
com = gridfile.read(write(body=pgm([[0, 254]], comment=True)))
check("a comment line in the PGM header is skipped", com.cells == "#.", com.cells)

# the YAML subset
rich = YAML.replace("image: m.pgm", "# a map\nimage: \"m.pgm\"   # the image\nmode: trinary\n").replace("0.05", "5e-2")
r = gridfile.read(write(yaml=rich))
check("comments, a quoted image, `mode: trinary` and an exponent number are read", r.image == "m.pgm" and r.resolution_m == 0.05 and r.cells == g.cells, (r.image, r.resolution_m))
crlf = gridfile.read(write(yaml=YAML.replace("\n", "\r\n")))
check("CRLF line ends are read", crlf.cells == g.cells)
for label, yaml, why in (("an unknown key", YAML + "trinary_cost: 3\n", "trinary_cost"),
                         ("a key twice", YAML + "negate: 0\n", "given twice"),
                         ("a missing key", YAML.replace("negate: 0\n", ""), "negate"),
                         ("an indented line", YAML + "  extra: 1\n", "indented"),
                         ("a nested value", YAML.replace("origin: [-0.1, 0.2, 0.0]", "origin:\n"), "origin"),
                         ("a list over lines", YAML.replace("origin: [-0.1, 0.2, 0.0]", "origin: [-0.1, 0.2,"), "does not end"),
                         ("a line with no key", YAML + "just words\n", "not a `key: value`"),
                         ("an anchor", YAML.replace("m.pgm", "&a m.pgm"), "outside the YAML subset"),
                         ("scale mode", YAML + "mode: scale\n", "scale"),
                         ("a turned origin", YAML.replace("0.2, 0.0]", "0.2, 0.3]"), "yaw"),
                         ("origin with two numbers", YAML.replace("[-0.1, 0.2, 0.0]", "[0.1, 0.2]"), "three numbers"),
                         ("a string origin", YAML.replace("[-0.1, 0.2, 0.0]", "left"), "three numbers"),
                         ("a resolution of 0", YAML.replace("0.05", "0"), "resolution"),
                         ("a resolution that is not a number", YAML.replace("resolution: 0.05", "resolution: fine"), "a number"),
                         ("a non-finite number", YAML.replace("resolution: 0.05", "resolution: nan"), "finite"),
                         ("negate 2", YAML.replace("negate: 0", "negate: 2"), "negate"),
                         ("negate true", YAML.replace("negate: 0", "negate: true"), "negate"),
                         ("a threshold over 1", YAML.replace("0.65", "1.5"), "occupied_thresh"),
                         ("free over occupied", YAML.replace("0.196", "0.7"), "free_thresh"),
                         ("an image with a path", YAML.replace("m.pgm", "../m.pgm"), "own folder"),
                         ("an empty file", "", "image")):
    ok, said = refused(why, lambda: gridfile.read(write(yaml=yaml)))
    check(f"refused: {label}, naming {why!r}", ok, said)
ok, said = refused("m.yaml:1", lambda: gridfile.read(write(yaml="  image: m.pgm\n")))
check("a refusal names the file and the line", ok, said)

# the PGM
for label, body, why in (("a P2 file", b"P2\n2 1\n255\n0 255\n", "P2 (ASCII)"),
                         ("not a PGM", b"\x89PNG\r\n", "not a PGM"),
                         ("a body that is short", b"P5\n2 2\n255\n\x00\x00\x00", "needs 4 pixel bytes"),
                         ("a body that is long", b"P5\n2 1\n255\n\x00\x00\x00", "needs 2 pixel bytes"),
                         ("16 bits", b"P5\n1 1\n65535\n\x00\x00", "8-bit"),
                         ("a pixel over maxval", b"P5\n2 1\n15\n\x00\x30", "maxval"),
                         ("a header cut off", b"P5\n3 ", "header ends"),
                         ("a letter in the header", b"P5\nx 1\n255\n\x00", "where a number is")):
    ok, said = refused(why, lambda: gridfile.read(write(body=body)))
    check(f"refused: {label}, naming {why!r}", ok, said)

# the missing files
ok, said = refused("cannot be read", lambda: gridfile.read(tmp / "nowhere" / "m.yaml"))
check("a YAML that is not there is refused, naming the path", ok and "nowhere" in said, said)
lone = write()
(lone.parent / "m.pgm").unlink()
ok, said = refused("'m.pgm' cannot be read", lambda: gridfile.read(lone))
check("a YAML whose image is not there is refused, naming the image", ok, said)

# the sha256 of the pair
p = write()
yb, pb = p.read_bytes(), (p.parent / "m.pgm").read_bytes()
want = hashlib.sha256(yb + b"\0" + pb).hexdigest()
check("the pair's sha256 is the sha256 of the YAML's bytes, a NUL, the PGM's bytes, and the reader says it",
      gridfile.pair_sha256(yb, pb) == want == gridfile.read(p).sha256, want)
check("the right sha256 is accepted", gridfile.read(p, sha256=want).sha256 == want)
ok, said = refused("sha256", lambda: gridfile.read(p, sha256="0" * 64))
check("a wrong sha256 is refused naming both the pair's and the one given", ok and want in said and "0" * 64 in said, said)
pg = gridfile.parse(yb, pb, "up.yaml")
check("parse: bytes in memory give what read gives from the files, and the name is only a name",
      (pg.cells, pg.width, pg.height, pg.resolution_m, pg.origin, pg.sha256, pg.image) == (gridfile.read(p).cells, 4, 3, 0.05, (-0.1, 0.2), want, "m.pgm")
      and str(pg.yaml_path) == "up.yaml")
ok, said = refused("sha256", lambda: gridfile.parse(yb, pb, "up.yaml", sha256="0" * 64))
check("parse: a wrong sha256 is refused naming both", ok and want in said and "0" * 64 in said, said)
ok, said = refused("P5", lambda: gridfile.parse(yb, b"P6\n1 1\n255\n\0", "up.yaml"))
check("parse: the PGM's rules are the reader's", ok, said)
ok, said = refused("UTF-8", lambda: gridfile.parse(b"\xff\xfe", pb, "up.yaml"))
check("parse: a YAML that is not text is refused", ok, said)
q = write(rows=[[0, 254, 205, 129], [254, 254, 0, 0], [205, 205, 254, 254]])
check("one pixel changed is another map: the sha256 differs", gridfile.read(q).sha256 != want)
q2 = write(yaml=YAML.replace("0.05", "0.050"))
check("the YAML changed is another map: the sha256 differs", gridfile.read(q2).sha256 != want)

# the writer (step S2: the scene's converter hands the navigator a pair)
cells = "#.?" + ".#." + "??#" + "..."          # 3 wide, 4 high, the lowest row first
w1 = gridfile.write(tmp / "w1", "grid", cells, 3, 4, 0.05, (-1.5, 0.25))
g = gridfile.read(w1)
check("write: the pair reads back as it was written: cells (lowest row first), size, cell and origin",
      w1 == tmp / "w1" / "grid.yaml" and (g.cells, g.width, g.height, g.resolution_m, g.origin) == (cells, 3, 4, 0.05, (-1.5, 0.25)), g.cells)
check("write: the image's first row is the top (the grid's last row)",
      (tmp / "w1" / "grid.pgm").read_bytes().endswith(bytes([254, 254, 254, 205, 205, 0, 254, 0, 254, 0, 254, 205])))
w2 = gridfile.write(tmp / "w2", "grid", cells, 3, 4, 0.05, (-1.5, 0.25))
check("write: the same grid is the same pair, byte for byte", gridfile.read(w2).sha256 == g.sha256)
check("write: another origin is another pair", gridfile.read(gridfile.write(tmp / "w3", "grid", cells, 3, 4, 0.05, (-1.5, 0.3))).sha256 != g.sha256)
for why, args in (("a cell count that is not the size", (cells[:-1], 3, 4)), ("a character that is not a state", ("#.x" * 4, 3, 4)),
                  ("no width", ("", 0, 4))):
    ok, said = refused("needs", lambda: gridfile.write(tmp / "w4", "grid", args[0], args[1], args[2], 0.05, (0.0, 0.0)))
    check(f"must fail: write refuses {why}", ok, said)

# encode: the pair's bytes without the files (step S6: a live map Mission Control saves is stored as an upload is)
ey, ep = gridfile.encode(cells, 3, 4, 0.05, (-1.5, 0.25), "grid")
check("encode: the pair `write` writes, byte for byte (the YAML's text and the PGM's bytes)", ey == w1.read_bytes() and ep == (tmp / "w1" / "grid.pgm").read_bytes())
check("encode: parses as the grid it was made from, with the sha256 the written pair has",
      gridfile.parse(ey, ep).cells == cells and gridfile.parse(ey, ep).sha256 == g.sha256)
check("encode: the image is named as asked", b"image: other.pgm\n" in gridfile.encode(cells, 3, 4, 0.05, (0.0, 0.0), "other")[0])
ok, said = refused("needs", lambda: gridfile.encode(cells[:-1], 3, 4, 0.05, (0.0, 0.0), "grid"))
check("must fail: encode refuses a cell count that is not the size", ok, said)

check.done()
