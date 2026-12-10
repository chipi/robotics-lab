"""An occupancy grid file: ROS `map_server`'s PGM + YAML pair (RFC-0040 section 3.2, step S1), read by the navigator for a prior map. Standard
library only: the YAML is a subset read here (the dependency a full reader would be is not taken), the PGM is `P5`.

    g = gridfile.read("maps/flat.yaml", sha256="ab12...")      # GridFileError, naming the file and the rule, for anything outside what follows
    g = gridfile.parse(yaml_bytes, pgm_bytes)                  # the same from bytes in memory (Mission Control checks an upload before it keeps it)
    g.cells, g.width, g.height, g.resolution_m, g.origin      # "#" occupied, "." free, "?" unknown; rows lowest-y first, the core's grid
    gridfile.write(folder, "flat", cells, w, h, 0.05, (x0, y0))   # a converter's grid (runfile.scenemap) as the pair the reader takes

The YAML subset: one `key: value` per line, no indentation, no nesting, no anchors, no multi-line values; `#` starts a comment; a value is a
number, a string (plain or in quotes) or a flow list of numbers (`[-5.0, -5.0, 0.0]`). Keys: `image`, `resolution`, `origin`, `negate`,
`occupied_thresh`, `free_thresh` (all six required) and `mode` (optional, `trinary` only). Any other key is refused, naming it. `image` is a
file name in the YAML's own folder (no path), `origin` is `[x, y, 0]` (a nonzero yaw is refused: the core's grid is axis aligned, the operator
turns a map with the anchor), `negate` is 0 or 1.

The pixels: an 8-bit `P5` PGM whose first row is the top. `occ = (maxval - pixel) / maxval`, or `pixel / maxval` with `negate`; above
`occupied_thresh` the cell is occupied, below `free_thresh` free, between them unknown (the trinary mode of `map_server`: from memory of its
documentation, not checked against an installed one).

The map's identity is the sha256 of the pair, `pair_sha256`: the YAML's bytes, a NUL, the PGM's bytes. The bytes hashed are the bytes parsed, so
a file that changes between the check and the read cannot be planned on unchecked; a map is immutable, a revision is a new file."""

from __future__ import annotations

import hashlib
import math
import re
from dataclasses import dataclass
from pathlib import Path

REQUIRED = ("image", "resolution", "origin", "negate", "occupied_thresh", "free_thresh")
KEYS = REQUIRED + ("mode",)
KEY_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*:(?:\s+(.*))?$")


class GridFileError(ValueError):
    """The pair is not a grid file this reader takes: said with the file and the rule."""


@dataclass(frozen=True)
class GridFile:
    yaml_path: Path
    image: str
    resolution_m: float
    origin: tuple              # (x, y) of the lower-left pixel's corner in the map's frame, metres
    negate: bool
    occupied_thresh: float
    free_thresh: float
    width: int
    height: int
    cells: str                 # width * height of "#", ".", "?": row-major from the lowest y (the image is flipped)
    sha256: str                # of the pair, `pair_sha256`


def pair_sha256(yaml_bytes: bytes, pgm_bytes: bytes) -> str:
    return hashlib.sha256(yaml_bytes + b"\0" + pgm_bytes).hexdigest()


def _scalar(text: str, where: str):
    t = text.strip()
    if len(t) >= 2 and t[0] == t[-1] and t[0] in "'\"":
        return t[1:-1]
    try:
        v = float(t)
    except ValueError:
        if not t or any(c in t for c in "[]{}&*!|>%@`,"):
            raise GridFileError(f"{where}: {text!r} is outside the YAML subset (a number, a string or a list of numbers)") from None
        return t
    if not math.isfinite(v):
        raise GridFileError(f"{where}: {text!r} is not a finite number")
    return int(v) if re.fullmatch(r"[+-]?\d+", t) else v


def _value(text: str | None, where: str):
    if text is None or not text.strip():
        raise GridFileError(f"{where}: no value (a nested or multi-line value is outside the YAML subset)")
    t = text.strip()
    if t.startswith("["):
        if not t.endswith("]"):
            raise GridFileError(f"{where}: a list that does not end on its line is outside the YAML subset")
        items = [i for i in t[1:-1].split(",")]
        out = [_scalar(i, where) for i in items]
        if not out or not all(isinstance(v, (int, float)) for v in out):
            raise GridFileError(f"{where}: a list is of numbers")
        return out
    return _scalar(t, where)


def _strip_comment(line: str) -> str:
    quote = None
    for i, c in enumerate(line):
        if quote:
            if c == quote:
                quote = None
        elif c in "'\"":
            quote = c
        elif c == "#" and (i == 0 or line[i - 1].isspace()):
            return line[:i]
    return line


def parse_yaml(text: str, name: str = "yaml") -> dict:
    """The subset above as a dict; GridFileError for a line, a key or a value outside it."""
    out: dict = {}
    for n, raw in enumerate(text.splitlines(), 1):
        line = _strip_comment(raw).rstrip()
        if not line.strip():
            continue
        where = f"{name}:{n}"
        if line[0].isspace():
            raise GridFileError(f"{where}: an indented line is outside the YAML subset (flat `key: value` lines only)")
        m = KEY_RE.match(line)
        if not m:
            raise GridFileError(f"{where}: {line!r} is not a `key: value` line (the YAML subset)")
        key = m.group(1)
        if key not in KEYS:
            raise GridFileError(f"{where}: the key {key!r} is outside the grid file's subset ({', '.join(KEYS)})")
        if key in out:
            raise GridFileError(f"{where}: the key {key!r} is given twice")
        out[key] = _value(m.group(2), f"{where} {key}")
    return out


def _number(meta: dict, key: str, name: str, lo=None, hi=None, above=None) -> float:
    v = meta[key]
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        raise GridFileError(f"{name}: {key} is a number, not {v!r}")
    if (lo is not None and v < lo) or (hi is not None and v > hi) or (above is not None and v <= above):
        bound = f"above {above}" if above is not None else f"from {lo} to {hi}"
        raise GridFileError(f"{name}: {key} is {v}, it must be {bound}")
    return float(v)


def _checked(meta: dict, name: str) -> dict:
    for key in REQUIRED:
        if key not in meta:
            raise GridFileError(f"{name}: the key {key!r} is missing (a grid file has {', '.join(REQUIRED)})")
    mode = meta.get("mode", "trinary")
    if mode != "trinary":
        raise GridFileError(f"{name}: mode {mode!r} is not read, only trinary (the pixels' three states)")
    image = meta["image"]
    if not isinstance(image, str) or not image or "/" in image or "\\" in image or image in (".", ".."):
        raise GridFileError(f"{name}: image must be a file name in the YAML's own folder, not {image!r}")
    origin = meta["origin"]
    if not isinstance(origin, list) or len(origin) != 3:
        raise GridFileError(f"{name}: origin is [x, y, yaw], three numbers, not {origin!r}")
    if origin[2] != 0:
        raise GridFileError(f"{name}: origin's yaw is {origin[2]}: a turned map is not read (the core's grid is axis aligned); give the turn as the anchor's yaw")
    negate = meta["negate"]
    if negate not in (0, 1) or isinstance(negate, bool):
        raise GridFileError(f"{name}: negate is 0 or 1, not {negate!r}")
    occ, free = _number(meta, "occupied_thresh", name, 0.0, 1.0), _number(meta, "free_thresh", name, 0.0, 1.0)
    if free > occ:
        raise GridFileError(f"{name}: free_thresh {free} is above occupied_thresh {occ}")
    return {"image": image, "resolution_m": _number(meta, "resolution", name, above=0.0), "origin": (float(origin[0]), float(origin[1])),
            "negate": bool(negate), "occupied_thresh": occ, "free_thresh": free}


def read_pgm(data: bytes, name: str = "pgm") -> tuple:
    """(width, height, maxval, pixels): a binary 8-bit PGM, `P5`; its first pixel is the top left."""
    if data[:2] == b"P2":
        raise GridFileError(f"{name}: a P2 (ASCII) PGM is not read, only P5 (binary)")
    if data[:2] != b"P5":
        raise GridFileError(f"{name}: not a PGM: it starts {data[:2]!r}, a P5 starts P5")
    pos, tokens = 2, []
    while len(tokens) < 3:
        while pos < len(data) and data[pos:pos + 1].isspace():
            pos += 1
        if pos >= len(data):
            raise GridFileError(f"{name}: the header ends before width, height and maxval")
        if data[pos:pos + 1] == b"#":
            while pos < len(data) and data[pos:pos + 1] != b"\n":
                pos += 1
            continue
        start = pos
        while pos < len(data) and not data[pos:pos + 1].isspace():
            pos += 1
        word = data[start:pos]
        if not word.isdigit():
            raise GridFileError(f"{name}: the header has {word!r} where a number is")
        tokens.append(int(word))
    pos += 1                                  # the one whitespace byte after maxval
    w, h, maxval = tokens
    if w < 1 or h < 1:
        raise GridFileError(f"{name}: the image is {w} x {h}")
    if not 1 <= maxval <= 255:
        raise GridFileError(f"{name}: maxval {maxval}: only 8-bit pixels (1 to 255) are read")
    pixels = data[pos:]
    if len(pixels) != w * h:
        raise GridFileError(f"{name}: {w} x {h} needs {w * h} pixel bytes and the file has {len(pixels)}")
    if max(pixels) > maxval:
        raise GridFileError(f"{name}: a pixel is {max(pixels)}, over the header's maxval {maxval}")
    return w, h, maxval, pixels


def trinary(pixel: int, maxval: int, negate: bool, occupied_thresh: float, free_thresh: float) -> str:
    occ = pixel / maxval if negate else (maxval - pixel) / maxval
    return "#" if occ > occupied_thresh else "." if occ < free_thresh else "?"


PIXEL = {"#": 0, ".": 254, "?": 205}     # map_saver's values; read back with `negate: 0`, 0.65 and 0.196 as occupied, free, unknown


def encode(cells: str, width: int, height: int, resolution_m: float, origin: tuple, name: str) -> tuple:
    """The pair for a grid in the core's layout (`cells` row-major from the lowest y) as bytes, `(yaml, pgm)`, the YAML naming `<name>.pgm` as its image
    (the PGM's first row the top). The bytes depend on the arguments alone, so the same grid is the same pair, sha256 and all."""
    if len(cells) != width * height or width < 1 or height < 1 or set(cells) - set(PIXEL):
        raise GridFileError(f"{name}: {width} x {height} needs {width * height} cells of # . ?, not {len(cells)}")
    rows = [cells[r * width:(r + 1) * width] for r in range(height)]
    yaml = (f"image: {name}.pgm\nresolution: {float(resolution_m)!r}\norigin: [{float(origin[0])!r}, {float(origin[1])!r}, 0.0]\n"
            f"negate: 0\noccupied_thresh: 0.65\nfree_thresh: 0.196\n")
    return yaml.encode(), f"P5\n{width} {height}\n255\n".encode() + bytes(PIXEL[c] for row in reversed(rows) for c in row)


def write(folder, name: str, cells: str, width: int, height: int, resolution_m: float, origin: tuple) -> Path:
    """`encode`'s pair as files: `<name>.pgm` and `<name>.yaml` in `folder`, the YAML's path."""
    yaml, pgm = encode(cells, width, height, resolution_m, origin, name)
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{name}.pgm").write_bytes(pgm)
    (folder / f"{name}.yaml").write_bytes(yaml)
    return folder / f"{name}.yaml"


def _meta(yaml_bytes: bytes, path: Path) -> dict:
    try:
        return _checked(parse_yaml(yaml_bytes.decode("utf-8"), path.name), path.name)
    except UnicodeDecodeError:
        raise GridFileError(f"{path}: not UTF-8 text") from None


def read(yaml_path, sha256: str | None = None) -> GridFile:
    """The pair `yaml_path` names, parsed. With `sha256`, the pair's must be that: a mismatch is refused naming both."""
    path = Path(yaml_path)
    try:
        yaml_bytes = path.read_bytes()
    except OSError as exc:
        raise GridFileError(f"{path}: cannot be read: {exc.strerror or exc}") from None
    meta = _meta(yaml_bytes, path)
    try:
        pgm_bytes = (path.parent / meta["image"]).read_bytes()
    except OSError as exc:
        raise GridFileError(f"{path.name}: its image {meta['image']!r} cannot be read from {path.parent}: {exc.strerror or exc}") from None
    return parse(yaml_bytes, pgm_bytes, path, sha256)


def parse(yaml_bytes: bytes, pgm_bytes: bytes, yaml_path="map.yaml", sha256: str | None = None) -> GridFile:
    """The pair as bytes already in memory (an upload, checked before it is kept): what `read` makes of the files, with `yaml_path` only a name
    for the messages and the result. The bytes hashed are the bytes parsed."""
    path = Path(yaml_path)
    meta = _meta(yaml_bytes, path)
    digest = pair_sha256(yaml_bytes, pgm_bytes)
    if sha256 is not None and digest != sha256:
        raise GridFileError(f"{path}: the pair's sha256 is {digest}, the goal names {sha256}: a map is immutable, so this is not the map it was told")
    w, h, maxval, pixels = read_pgm(pgm_bytes, meta["image"])
    table = bytes(ord(trinary(p, maxval, meta["negate"], meta["occupied_thresh"], meta["free_thresh"])) for p in range(256))
    rows = [pixels[r * w:(r + 1) * w].translate(table).decode("ascii") for r in range(h)]
    return GridFile(path, meta["image"], meta["resolution_m"], meta["origin"], meta["negate"], meta["occupied_thresh"], meta["free_thresh"],
                    w, h, "".join(reversed(rows)), digest)
