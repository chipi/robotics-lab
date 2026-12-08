"""A LEGO robot's description (RFC-0011) from an LDraw model: robot.urdf and one STL per link and colour.

Run with the Python of apps/observatory/.venv (standard library only; the parts library is ldraw.org's complete.zip unpacked in
~/opt/ldraw, or $LDRAW_DIR / --library):
    apps/observatory/.venv/bin/python robots/ldraw/from_ldraw.py <robot> [<robot> ...] [--library DIR]    # or: make robots-lego
    apps/observatory/.venv/bin/python robots/ldraw/from_ldraw.py --tree <robot>      # every part, where it is, which link takes it

`robots/<robot>/kinematics.json` names the model (`source`, an .mpd/.ldr beside it) and says what LDraw does not: which
parts make which link, and each joint.

  {"source": "x.mpd", "entry": "main.ldr", "yaw_deg": 0, "pitch_deg": 0, "detail": "low", "studs": true,
   "drop":  [selector, ...],                       parts left out (cables)
   "root":  "chassis",
   "links": {"chassis": {"rest": true}, "wheel_l": {"include": [selector, ...]}},
   "joints": [{"name": "left", "type": "continuous", "parent": "chassis", "child": "wheel_l",
               "axis": {"part": selector, "origin": [x, y, z], "dir": [x, y, z]}      # the first part the selector matches: its own frame, LDU
                     | {"frame": "submodel", "within": selector, ...same}             # the frame of that submodel's first instance
                     | {"ldraw_origin": [x, y, z], "ldraw_dir": [x, y, z]},           # the model's own frame, LDU
               "limit": [lower, upper]}]}                                              # radians, revolute only

An axis may give `"robot_dir": [x, y, z]` instead of `dir`: the direction in the robot's frame (the pivot is still `origin`).
A `fixed` joint needs no axis (the child sits at its parent's frame) or gives one for its pivot only.
`yaw_deg` and `pitch_deg` turn the whole model into the robot frame (a model posed nose-down, or facing another way).
`detail: "low"` takes LDraw's low-resolution primitives (p/8/) where there are, `studs: false` leaves studs out.

An `mjcf` block makes robot.xml too (MuJoCo, RFC-0037, level 1: stand-in physics, every number an assumption until measured):
  "mjcf": {"mass_kg": 0.7, "mass_basis": "text saying where the mass is from",         the total, spread over the bodies by volume
           "visual_only_colours": [256],                       colours kept out of the collision hull (the track links)
           "tracks": [{"name": "left", "wheels": ["left_idler", "left"]}, ...],   the joints that are a track's wheels; they and
           "road_wheels": 2,                                   this many more between them are driven cylinders, `wheel_width_m` wide,
           "wheel_width_m": 0.02, "wheel_friction": 1.0,       as high as the first wheel's pivot; a hull per other link
           "motor": {"torque_nm": 0.5, "kv": 0.2, "armature": 0.0001}, "passive": {"stiffness": 0.2, "damping": 0.005},
           "drop_m": 0.004}                                    the root spawns this far above its resting height
  A joint that is no track wheel gets a spring to its zero pose (`passive`) so it holds its place: a frictionloss creeps under gravity.
  A wheeled robot gives "wheels": ["left", "right"] (links, each also its joint's name) instead of tracks: the wheel is a cylinder as
  wide and as round as the link's mesh, its hinge the joint's axle (which must be a tyre's radius above the floor), and
  "caster": {"link": "caster", "radius_m": 0.0032}: that link (a fixed joint, its pivot the ball's centre) collides as a frictionless
  sphere. "motor" may add "no_load_rad_s", the wheel's speed at power 100 (a numeric of robot.xml, as is the track between the wheels).
  "sites": [{"name": "ultrasonic", "link": "chassis", "part": selector, "origin": [x, y, z], "dir": [x, y, z]}, ...] become sites of the
  MJCF (a sensor's place, pointing along dir; the forms of an axis above), for a world to put its rangefinder or IMU on.

A selector is {"submodel": name, "lines": [a, b], "part": regex, "colour": n}, every key optional, all must hold: the part
sits (at any depth) in a submodel whose short name (its file name after the last " - ", without extension; * matches any
run, case-insensitive) is `name`, at a line of that file numbered a..b (as --tree prints them: 1 is the line after
`0 FILE`); its part number matches the regex; its colour code is n. A list of selectors is all of them. When several
links match a part, the most specific selector (the deepest submodel) wins, then the later link. `rest` takes what no
link takes.

Conventions: 1 LDU = 0.4 mm. LDraw is right-handed with -Y up; the robot frame is ROS's (x forward, y left, z up):
forward = -z of LDraw (towards the viewer of LDraw's default view), left = +x, up = -y, then turned by `yaw_deg` about
z and `pitch_deg` about y. BFC winding is followed, so the STL normals face outwards. The model is moved so its lowest
point is at z = 0; the root link's frame sits at its bounding box's centre (`stand_z` in robot.json is that centre's
height); a joint's frame sits at its pivot, axes parallel to the root's, so every joint origin is a plain offset and
every rpy is 0.
"""

import fnmatch
import json
import math
import os
import re
import struct
import sys
from pathlib import Path

LDU = 0.0004
DEFAULT_LIBRARY = Path(os.environ.get("LDRAW_DIR", Path.home() / "opt" / "ldraw" / "ldraw"))
HERE = Path(__file__).resolve().parent
GREY = (0.5, 0.5, 0.5, 1.0)


def norm(name: str) -> str:
    return name.replace("\\", "/").strip().lower()


class Library:
    """The LDraw parts library: files by lower-case relative name (parts/, p/, parts/s/ as "s/x.dat", p/8/ as "8/x.dat")."""

    def __init__(self, root: Path):
        self.root = Path(root)
        if not (self.root / "LDConfig.ldr").is_file():
            raise FileNotFoundError(f"{root} is not an LDraw library (no LDConfig.ldr); see ~/opt/ldraw")
        self.index = {}
        for sub in ("parts", "p", "models"):               # first one wins
            base = self.root / sub
            if base.is_dir():
                for p in base.rglob("*"):
                    if p.is_file():
                        self.index.setdefault(norm(str(p.relative_to(base))), p)
        self.colours = {}
        for line in (self.root / "LDConfig.ldr").read_text(errors="replace").splitlines():
            m = re.search(r"!COLOUR\s+(\S+)\s+CODE\s+(\d+)\s+VALUE\s+#([0-9A-Fa-f]{6})(?:.*?ALPHA\s+(\d+))?", line)
            if m:
                c = m.group(3)
                self.colours[int(m.group(2))] = (int(c[0:2], 16) / 255, int(c[2:4], 16) / 255, int(c[4:6], 16) / 255,
                                                 int(m.group(4)) / 255 if m.group(4) else 1.0)

    def rgba(self, code: int) -> tuple:
        if code >= 0x2000000:                                   # direct colour 0x2RRGGBB
            return ((code >> 16 & 255) / 255, (code >> 8 & 255) / 255, (code & 255) / 255, 1.0)
        return self.colours.get(code, GREY)


class Source:
    """The files of one model: those an .mpd embeds, else the .ldr itself; resolved before the library."""

    def __init__(self, path: Path, library: Library, entry: str | None = None, detail: str = "low"):
        self.library, self.detail = library, detail
        self.files = {}                                         # lower-case name -> [parsed lines]
        self.kinds = {}                                         # lower-case name -> "Part" / "Model" / ...
        self.cache = {}
        text = Path(path).read_text(errors="replace")
        chunks, cur = [], None
        for raw in text.splitlines():
            if re.match(r"0\s+FILE\s", raw, re.I):
                cur = [raw.split(None, 2)[2].strip(), []]
                chunks.append(cur)
            elif cur is not None:
                cur[1].append(raw)
        if not chunks:                                          # a plain .ldr
            chunks = [[Path(path).name, text.splitlines()]]
        for name, lines in chunks:
            self.files[norm(name)] = parse(lines)
            self.kinds[norm(name)] = next((m.group(1) for m in (re.match(r"0\s+!LDRAW_ORG\s+(\S+)", l, re.I) for l in lines) if m), "Model")
        self.main = norm(entry) if entry else norm(chunks[0][0])
        if self.main not in self.files:
            raise KeyError(f"{entry}: no such file in {path}; has {sorted(self.files)}")

    def resolve(self, name: str):
        """(lines, kind) for a referenced file name: the model's own files, then parts/, p/ (low-res 8/ first when asked)."""
        n = norm(name)
        if n in self.files:
            return self.files[n], self.kinds[n], n
        if self.detail == "low" and ("8/" + n) in self.library.index:
            p = self.library.index["8/" + n]
        elif n in self.library.index:
            p = self.library.index[n]
        else:
            return None, None, n
        if p not in self.cache:
            text = p.read_text(errors="replace").splitlines()
            kind = next((m.group(1) for m in (re.match(r"0\s+!LDRAW_ORG\s+(\S+)", l, re.I) for l in text) if m), "Part")
            self.cache[p] = (parse(text), kind)
        lines, kind = self.cache[p]
        return lines, kind, n


def parse(lines: list) -> list:
    """Parsed lines: ("tri", colour, [9 floats], cw), ("sub", colour, matrix(12), file, invert, lineno), in file order.
    cw: the file's winding is clockwise at this line (BFC); invert: BFC INVERTNEXT preceded."""
    out, cw, invert = [], False, False
    for no, raw in enumerate(lines, 1):
        t = raw.split()
        if not t:
            continue
        if t[0] == "0":
            if len(t) > 1 and t[1].upper() == "BFC":
                w = [x.upper() for x in t[2:]]
                if "INVERTNEXT" in w:
                    invert = True
                if "CW" in w:
                    cw = True
                elif "CCW" in w:
                    cw = False
            continue
        try:
            if t[0] == "1" and len(t) >= 15:
                x, y, z, a, b, c, d, e, f, g, h, i = (float(v) for v in t[2:14])
                out.append(("sub", int(t[1]), [a, b, c, x, d, e, f, y, g, h, i, z], " ".join(t[14:]), invert, no))
            elif t[0] == "3" and len(t) >= 11:
                out.append(("tri", int(t[1]), [float(v) for v in t[2:11]], cw))
            elif t[0] == "4" and len(t) >= 14:
                v = [float(x) for x in t[2:14]]
                out.append(("tri", int(t[1]), v[0:9], cw))
                out.append(("tri", int(t[1]), v[0:3] + v[6:12], cw))
        except ValueError:
            pass
        invert = False if t[0] == "1" else invert
    return out


def det3(m: list) -> float:
    a, b, c, x, d, e, f, y, g, h, i, z = m
    return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)


def mmul(p: list, q: list) -> list:
    """The 3x4 transform p after q, each [a b c x d e f y g h i z]."""
    pa, pb, pc, px, pd, pe, pf, py, pg, ph, pi, pz = p
    qa, qb, qc, qx, qd, qe, qf, qy, qg, qh, qi, qz = q
    return [pa * qa + pb * qd + pc * qg, pa * qb + pb * qe + pc * qh, pa * qc + pb * qf + pc * qi, pa * qx + pb * qy + pc * qz + px,
            pd * qa + pe * qd + pf * qg, pd * qb + pe * qe + pf * qh, pd * qc + pe * qf + pf * qi, pd * qx + pe * qy + pf * qz + py,
            pg * qa + ph * qd + pi * qg, pg * qb + ph * qe + pi * qh, pg * qc + ph * qf + pi * qi, pg * qx + ph * qy + pi * qz + pz]


IDENT = [1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 0.0, 1.0, 0.0]


def apply(m: list, p: tuple) -> tuple:
    x, y, z = p
    return (m[0] * x + m[1] * y + m[2] * z + m[3], m[4] * x + m[5] * y + m[6] * z + m[7], m[8] * x + m[9] * y + m[10] * z + m[11])


def flatten(src: Source, name: str, memo: dict, studs: bool = True) -> list:
    """A file's triangles in its own frame: [(colour, (v0, v1, v2))], colour 16 where it inherits, wound counter-clockwise."""
    n = norm(name)
    if n in memo:
        return memo[n]
    lines, _, _ = src.resolve(n)
    out = []
    memo[n] = out
    if lines is None:
        src.missing.add(n)
        return out
    for ln in lines:
        if ln[0] == "tri":
            v = ln[2]
            a, b, c = (v[0], v[1], v[2]), (v[3], v[4], v[5]), (v[6], v[7], v[8])
            out.append((16 if ln[1] == 24 else ln[1], (a, c, b) if ln[3] else (a, b, c)))
        else:
            _, col, m, f, invert, _ = ln
            col = 16 if col == 24 else col
            if not studs and re.fullmatch(r"(\d+/)?stud[0-9a-z]*\.dat", norm(f)):
                continue
            flip = invert != (det3(m) < 0)
            for c, (a, b, cc) in flatten(src, f, memo, studs):
                a, b, cc = apply(m, a), apply(m, b), apply(m, cc)
                out.append((col if c == 16 else c, (a, cc, b) if flip else (a, b, cc)))
    return out


class Instance:
    """One leaf part placed in the model."""

    def __init__(self, file: str, matrix: list, colour: int, path: tuple, depth_files: tuple, frames: tuple):
        self.file, self.matrix, self.colour, self.path, self.files, self.frames = file, matrix, colour, path, depth_files, frames
        self.link = None

    @property
    def part(self) -> str:
        return Path(self.file).stem


def walk(src: Source, name: str | None = None, matrix: list = IDENT, colour: int = 16, path: tuple = (), files: tuple = (),
         frames: tuple = ()):
    """Every leaf part (a library part, or an embedded .dat/Part) under `name`, in order, with its world matrix, its colour
    (16 resolved to the nearest real one), its path ((file, line number), ...) from the entry down, and the world frame
    of each file on that path (`frames`, one per entry of `files`, the part's own last)."""
    name = name or src.main
    lines, _, _ = src.resolve(name)
    files = files + (norm(name),)
    frames = frames + (matrix,)
    for ln in lines or []:
        if ln[0] != "sub":
            continue
        _, col, m, f, _inv, no = ln
        col = colour if col in (16, 24) else col
        mm = mmul(matrix, m)
        sub, kind, n = src.resolve(f)
        p = path + ((norm(name), no),)
        if sub is None:
            src.missing.add(n)
            continue
        if n.endswith(".dat") or n not in src.files:
            yield Instance(n, mm, col, p, files + (n,), frames + (mm,))
        else:
            yield from walk(src, n, mm, col, p, files, frames)


def stem(file: str) -> str:
    """A model file's short name: after the last " - ", without its extension ("31313 - track3r.ldr" -> "track3r")."""
    return Path(file.rsplit(" - ", 1)[-1]).stem


def matches(sel, inst: Instance) -> int:
    """How specifically the selector matches the instance (0: not at all, else 1 + the depth of the submodel it names). A list
    of selectors is all of them (the sum of their depths)."""
    if isinstance(sel, list):
        got = [matches(s, inst) for s in sel]
        return 0 if not all(got) else sum(got)
    spec = 1
    if "submodel" in sel:
        key = sel["submodel"].lower()
        hit = [i for i, f in enumerate(inst.files[:-1]) if fnmatch.fnmatchcase(stem(f), key)]
        if "lines" in sel:
            lo, hi = sel["lines"]
            hit = [i for i in hit if lo <= inst.path[i][1] <= hi]
        if not hit:
            return 0
        spec += max(hit) + 1
    elif "lines" in sel:
        raise ValueError(f"a selector with lines needs a submodel: {sel}")
    if "part" in sel and not re.fullmatch(sel["part"], inst.part, re.I):
        return 0
    if "colour" in sel and inst.colour != sel["colour"]:
        return 0
    return spec


def assign(cfg: dict, insts: list) -> None:
    """Give each instance its link (or "" when dropped), per the config's selectors."""
    links = cfg["links"]
    rest = [n for n, s in links.items() if s.get("rest")]
    for inst in insts:
        if any(matches(s, inst) for s in cfg.get("drop", [])):
            inst.link = ""
            continue
        best = (0, -1, None)
        for k, (n, s) in enumerate(links.items()):
            for sel in s.get("include", []):
                sc = matches(sel, inst)
                if sc and (sc, k) > best[:2]:
                    best = (sc, k, n)
        inst.link = best[2] or (rest[0] if rest else None)
        if inst.link is None:
            raise ValueError(f"no link takes {inst.file} at {inst.path}; give one `rest`")




def ros(yaw_deg: float = 0.0, pitch_deg: float = 0.0) -> list:
    """LDraw (x right, y down, z away from the viewer) to the robot frame, rotation only: x = -z, y = x, z = -y; then yaw about
    z, then pitch about y (ROS: positive pitch lowers the nose)."""
    c, s = math.cos(math.radians(yaw_deg)), math.sin(math.radians(yaw_deg))
    cp, sp = math.cos(math.radians(pitch_deg)), math.sin(math.radians(pitch_deg))
    yaw = [-s, 0.0, -c, 0.0, c, 0.0, -s, 0.0, 0.0, -1.0, 0.0, 0.0]
    return mmul([cp, 0.0, sp, 0.0, 0.0, 1.0, 0.0, 0.0, -sp, 0.0, cp, 0.0], yaw)


def write_stl(path: Path, tris: list) -> None:
    """Binary STL of [(a, b, c)] points in metres, flat normals from the winding."""
    with open(path, "wb") as fh:
        fh.write(b"robotics-lab from LDraw".ljust(80, b" "))
        fh.write(struct.pack("<I", len(tris)))
        buf = bytearray()
        for a, b, c in tris:
            ux, uy, uz = b[0] - a[0], b[1] - a[1], b[2] - a[2]
            vx, vy, vz = c[0] - a[0], c[1] - a[1], c[2] - a[2]
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            ln = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            buf += struct.pack("<12fH", nx / ln, ny / ln, nz / ln, *a, *b, *c, 0)
        fh.write(buf)


def read_stl(path: Path) -> list:
    """The triangles [(a, b, c)] of a binary STL."""
    data = Path(path).read_bytes()
    n = struct.unpack_from("<I", data, 80)[0]
    if len(data) != 84 + 50 * n:
        raise ValueError(f"{path}: not a binary STL ({len(data)} bytes for {n} triangles)")
    out = []
    for i in range(n):
        f = struct.unpack_from("<12f", data, 84 + 50 * i)
        out.append((f[3:6], f[6:9], f[9:12]))
    return out


def unit(v: list) -> list:
    n = math.sqrt(sum(c * c for c in v)) or 1.0
    return [c / n for c in v]


def write_mjcf(cfg: dict, name: str, out: Path, order: list, pivots: dict, axes: dict, visuals: dict, hulls: dict, stand_z: float,
               sites: list | None = None) -> dict:
    """robot.xml (RFC-0037): the MuJoCo description of the links and joints robot.urdf has. Level 1, so the physics is stand-ins:
    each link's meshes are visual only; its collision is the convex hull MuJoCo takes of `<link>_collision.stl` (the link's
    triangles but the `visual_only_colours`, the track links). Each track is a row of wheels as wide as the track and as high as
    its sprocket's centre: the URDF's own wheel joints (`tracks[].wheels`) plus `road_wheels` between them, each velocity
    driven, all collision cylinders. The mass `mass_kg` is an assumption spread over the bodies by the volume of their bounding
    shape. The keys of the `mjcf` block are in this file's docstring."""
    mj = cfg["mjcf"]
    root = cfg["root"]
    by_child = {j["child"]: j for j in cfg.get("joints", [])}
    wheels = mj.get("wheels")
    if wheels:                                                  # a wheeled robot: the named joints are the wheels, as the mesh has them
        drive = {w: [w] for w in wheels}
        pts = [p for w in wheels for t in hulls[w] for p in t]  # each wheel's triangles are about its own hinge
        radius = max(math.hypot(p[0], p[2]) for p in pts)
        width = max(p[1] for p in pts) - min(p[1] for p in pts)
    else:
        drive = {t["name"]: list(t["wheels"]) for t in mj["tracks"]}
        radius = pivots[drive[next(iter(drive))][0]][2]         # the sprocket's centre height above the floor
        width = mj.get("wheel_width_m", 0.02)
    caster = mj.get("caster")
    motor, passive = mj.get("motor", {}), mj.get("passive", {})
    mu = mj.get("wheel_friction", 1.0)
    fmt = lambda v: " ".join(f"{x:.6f}".rstrip("0").rstrip(".") if x else "0" for x in v)
    # every body: parent, offset from its parent, joint, what is driven, what it collides as
    bodies = {n: {"parent": by_child[n]["parent"] if n in by_child else None, "pos": None, "wheel": False, "driven": False} for n in order}
    for n in order[1:]:
        bodies[n]["pos"] = [pivots[n][i] - pivots[bodies[n]["parent"]][i] for i in range(3)]
    for track, ws in drive.items():
        for w in ws:
            if abs(pivots[w][2] - radius) > (1e-3 if wheels else 1e-6):
                raise ValueError(f"mjcf: wheel {w} is not at the height of {ws[0]}: a track's wheels share one radius" if not wheels else
                                 f"mjcf: wheel {w}'s axle is at {pivots[w][2]:.4f} m but its tyre is {radius:.4f} m: it does not touch the floor")
            bodies[w]["wheel"] = bodies[w]["driven"] = True
        xs = sorted(pivots[w][0] for w in ws)
        first = pivots[ws[0]]
        for k in range(1, mj.get("road_wheels", 0) + 1):
            x = xs[0] + (xs[-1] - xs[0]) * k / (mj.get("road_wheels", 0) + 1)
            parent = bodies[ws[0]]["parent"]
            bodies[f"{track}_w{k}"] = {"parent": parent, "wheel": True, "driven": True,
                                       "pos": [x - pivots[parent][0], first[1] - pivots[parent][1], first[2] - pivots[parent][2]]}
    # a collision shape for each body: its bounds (centre, size) in its own frame, and the volume of the shape that bounds it
    for n, b in bodies.items():
        if b["wheel"]:
            b["centre"], b["size"] = [0.0, 0.0, 0.0], [2 * radius, width, 2 * radius]
            b["volume"] = math.pi * radius * radius * width
        else:
            pts = [p for t in hulls.get(n) or [] for p in t]
            if not pts:
                raise ValueError(f"mjcf: link {n} has no collision triangles (all its colours are visual_only_colours?)")
            lo = [min(p[i] for p in pts) for i in range(3)]
            hi = [max(p[i] for p in pts) for i in range(3)]
            b["centre"], b["size"] = [(l + h) / 2 for l, h in zip(lo, hi)], [h - l for l, h in zip(lo, hi)]
            b["volume"] = b["size"][0] * b["size"][1] * b["size"][2]
            if not (caster and n == caster["link"]):
                write_stl(out / "meshes" / f"{n}_collision.stl", hulls[n])
    total_volume = sum(b["volume"] for b in bodies.values())
    for n, b in bodies.items():
        b["mass"] = mj["mass_kg"] * b["volume"] / total_volume
        m, (dx, dy, dz) = b["mass"], b["size"]
        if b["wheel"]:                                          # a solid cylinder about the hinge axis (y)
            b["inertia"] = [m * (3 * radius * radius + width * width) / 12, m * radius * radius / 2, m * (3 * radius * radius + width * width) / 12]
        else:                                                   # a solid box of the link's bounds
            b["inertia"] = [m * (dy * dy + dz * dz) / 12, m * (dx * dx + dz * dz) / 12, m * (dx * dx + dy * dy) / 12]
    children = {}
    for n in bodies:
        children.setdefault(bodies[n]["parent"], []).append(n)

    assets = []
    for n in order:
        for fn, _ in visuals.get(n, []):
            assets.append(f'    <mesh name="{Path(fn).stem}" file="{fn}" inertia="shell"/>\n')
        if not bodies[n]["wheel"] and not (caster and n == caster["link"]):
            assets.append(f'    <mesh name="{n}_collision" file="meshes/{n}_collision.stl" inertia="convex"/>\n')

    def body(n: str, depth: int) -> str:
        b, pad = bodies[n], "  " * (depth + 2)
        if n == root:
            head = f'<body name="{n}" pos="0 0 {stand_z + mj.get("drop_m", 0.004):.6f}">\n{pad}  <freejoint name="{n}_free"/>\n'
        else:
            head = f'<body name="{n}" pos="{fmt(b["pos"])}">\n'
            j = by_child.get(n)
            if j is None or j["type"] != "fixed":
                ax = axes[j["name"]] if j else [0.0, 1.0, 0.0]
                lim = f' range="{j["limit"][0]:.6f} {j["limit"][1]:.6f}"' if j and j["type"] == "revolute" else ""
                dyn = f' armature="{motor.get("armature", 1e-4)}"' if b["driven"] else \
                    f' stiffness="{passive.get("stiffness", 0.2)}" damping="{passive.get("damping", 0.005)}"'
                head += f'{pad}  <joint name="{j["name"] if j else n}" type="hinge" axis="{fmt(ax)}"{lim}{dyn}/>\n'
        head += f'{pad}  <inertial pos="{fmt(b["centre"])}" mass="{b["mass"]:.9g}" diaginertia="{" ".join(f"{x:.9g}" for x in b["inertia"])}"/>\n'
        for fn, (r, g, bl, a) in visuals.get(n, []):
            head += (f'{pad}  <geom type="mesh" mesh="{Path(fn).stem}" rgba="{r:.3f} {g:.3f} {bl:.3f} {a:.3f}" '
                     f'contype="0" conaffinity="0" group="2" density="0"/>\n')
        # contype 2 against conaffinity 1: the robot's bodies collide with the scene (contype 1, conaffinity 1) and not with each other
        if b["wheel"]:
            head += (f'{pad}  <geom type="cylinder" fromto="0 {-width / 2:.6f} 0 0 {width / 2:.6f} 0" size="{radius:.6f}" friction="{mu} 0.005 0.0001" '
                     f'contype="2" conaffinity="1" group="3" density="0"/>\n')
        elif caster and n == caster["link"]:                    # a ball rolls as well sideways as ahead: no friction, one contact point
            head += (f'{pad}  <geom type="sphere" size="{caster["radius_m"]:.6f}" condim="1" priority="1" '
                     f'contype="2" conaffinity="1" group="3" density="0"/>\n')
        else:
            head += f'{pad}  <geom type="mesh" mesh="{n}_collision" contype="2" conaffinity="1" group="3" density="0"/>\n'
        for sn, link, pos, direction in sites or []:
            if link == n:
                z = f' zaxis="{fmt(direction)}"' if direction else ""
                head += f'{pad}  <site name="{sn}" pos="{fmt([pos[i] - pivots[n][i] for i in range(3)])}"{z} size="0.002" group="4"/>\n'
        return head + "".join(pad + "  " + body(c, depth + 1).lstrip() for c in children.get(n, [])) + f'{pad}</body>\n'

    actuators = "".join(
        f'    <velocity name="{(by_child[n]["name"] if n in by_child else n)}" joint="{(by_child[n]["name"] if n in by_child else n)}" '
        f'kv="{motor.get("kv", 0.2)}" forcerange="-{motor.get("torque_nm", 0.5)} {motor.get("torque_nm", 0.5)}"/>\n'
        for n, b in bodies.items() if b["driven"])
    wheeled = ""
    if wheels:                                                  # what a test or a world needs of a wheeled base: its track, its motor's speed
        track = math.dist(pivots[wheels[0]], pivots[wheels[1]]) if len(wheels) == 2 else 0.0
        wheeled = f'    <numeric name="track_m" data="{track:.6f}"/>\n'
        if "no_load_rad_s" in motor:
            wheeled += f'    <numeric name="no_load_rad_s" data="{motor["no_load_rad_s"]}"/>\n'
    (out / "robot.xml").write_text(
        f'<mujoco model="{cfg.get("name", name)}">\n'
        f'  <!-- Generated by robots/ldraw/from_ldraw.py from {cfg["source"]}; do not edit. Level 1 (RFC-0037): stand-in physics.\n'
        f'       Mass {mj["mass_kg"]} kg: {mj["mass_basis"]} -->\n'
        f'  <compiler angle="radian"/>\n'
        f'  <option timestep="0.002" integrator="implicitfast"/>\n'
        f'  <custom>\n    <numeric name="wheel_radius_m" data="{radius:.6f}"/>\n    <numeric name="mass_kg" data="{mj["mass_kg"]}"/>\n'
        f'    <numeric name="stand_z_m" data="{stand_z:.6f}"/>\n{wheeled}  </custom>\n'
        f'  <asset>\n{"".join(assets)}  </asset>\n'
        f'  <worldbody>\n    {body(root, 0).lstrip()}  </worldbody>\n'
        f'  <actuator>\n{actuators}  </actuator>\n</mujoco>\n')
    return {"mass_kg": mj["mass_kg"], "bodies": len(bodies), "wheel_radius_m": round(radius, 4),
            "wheels": sorted(n for n, b in bodies.items() if b["wheel"])}


def build(folder: Path, library: Library | None = None, out: Path | None = None, log=print) -> dict:
    """robots/<robot>/kinematics.json and its model to robot.urdf and meshes/. Returns a summary."""
    folder = Path(folder)
    out = Path(out) if out else folder
    cfg = json.loads((folder / "kinematics.json").read_text())
    library = library or Library(DEFAULT_LIBRARY)
    src = Source(folder / cfg["source"], library, cfg.get("entry"), cfg.get("detail", "low"))
    src.missing = set()
    studs = cfg.get("studs", True)
    insts = list(walk(src))
    assign(cfg, insts)
    to_robot = mmul([LDU, 0.0, 0.0, 0.0, 0.0, LDU, 0.0, 0.0, 0.0, 0.0, LDU, 0.0], ros(cfg.get("yaw_deg", 0.0), cfg.get("pitch_deg", 0.0)))
    memo = {}
    geom = {}                                                   # link -> colour -> [tri in robot frame, metres, before the shift]
    n_parts = {}
    for inst in insts:
        if not inst.link:
            continue
        n_parts[inst.link] = n_parts.get(inst.link, 0) + 1
        m = mmul(to_robot, inst.matrix)
        flip = det3(m) < 0
        dst = geom.setdefault(inst.link, {})
        for c, (a, b, cc) in flatten(src, inst.file, memo, studs):
            a, b, cc = apply(m, a), apply(m, b), apply(m, cc)
            dst.setdefault(inst.colour if c == 16 else c, []).append((a, cc, b) if flip else (a, b, cc))
    root = cfg["root"]
    allpts = [p for cols in geom.values() for tris in cols.values() for t in tris for p in t]
    zmin = min(p[2] for p in allpts)
    rp = [p for tris in geom[root].values() for t in tris for p in t]
    lo = [min(p[i] for p in rp) for i in range(3)]
    hi = [max(p[i] for p in rp) for i in range(3)]
    root_origin = [(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, (lo[2] + hi[2]) / 2]
    root_origin[2] = (lo[2] + hi[2]) / 2

    def world(p):                                               # the robot frame of the model: lowest point on z = 0, root bbox centre at the origin xy
        return (p[0] - root_origin[0], p[1] - root_origin[1], p[2] - zmin)

    stand_z = root_origin[2] - zmin
    pivots = {root: (0.0, 0.0, stand_z)}
    axes = {}
    def place(ax: dict, what: str) -> tuple:
        """(point in the robot frame, direction in the robot frame or None) of an axis / site spec (the forms in the docstring)."""
        if "part" in ax or "frame" in ax:
            if "part" in ax:
                cand = [i for i in insts if matches(ax["part"], i)]
                frame = (lambda i: i.matrix)
            else:
                key = ax["frame"].lower()
                cand = [i for i in insts if any(fnmatch.fnmatchcase(stem(f), key) for f in i.files[:-1])
                        and ("within" not in ax or matches(ax["within"], i))]
                frame = (lambda i: i.frames[next(k for k, f in enumerate(i.files[:-1]) if fnmatch.fnmatchcase(stem(f), key))])
            if not cand:
                raise ValueError(f"{what}: nothing matches {ax.get('part') or ax['frame']}")
            fm = frame(cand[0])
            org = apply(fm, tuple(ax.get("origin", [0.0, 0.0, 0.0])))
            d = ax.get("dir")
            dr = None if d is None else (fm[0] * d[0] + fm[1] * d[1] + fm[2] * d[2], fm[4] * d[0] + fm[5] * d[1] + fm[6] * d[2],
                                         fm[8] * d[0] + fm[9] * d[1] + fm[10] * d[2])
        else:
            org, dr = tuple(ax["ldraw_origin"]), tuple(ax["ldraw_dir"])
        if "robot_dir" in ax:
            return world(apply(to_robot, org)), unit(ax["robot_dir"])
        if dr is None:
            return world(apply(to_robot, org)), None
        return world(apply(to_robot, org)), unit([to_robot[0] * dr[0] + to_robot[1] * dr[1] + to_robot[2] * dr[2],
                                                  to_robot[4] * dr[0] + to_robot[5] * dr[1] + to_robot[6] * dr[2],
                                                  to_robot[8] * dr[0] + to_robot[9] * dr[1] + to_robot[10] * dr[2]])

    for j in cfg.get("joints", []):
        ax = j.get("axis")
        if ax is None:
            if j["type"] != "fixed":
                raise ValueError(f"joint {j['name']}: a {j['type']} joint needs an axis")
            pivots[j["child"]], axes[j["name"]] = None, [0.0, 0.0, 1.0]
            continue
        pivots[j["child"]], axes[j["name"]] = place(ax, f"joint {j['name']}")
        if axes[j["name"]] is None:
            if j["type"] != "fixed":
                raise ValueError(f"joint {j['name']}: a {j['type']} joint's axis needs a dir")
            axes[j["name"]] = [0.0, 0.0, 1.0]
    for j in cfg.get("joints", []):                              # a fixed joint without a pivot of its own sits at its parent's
        if pivots[j["child"]] is None:
            pivots[j["child"]] = pivots[j["parent"]]
    missing = [n for n in cfg["links"] if n != root and n not in pivots]
    if missing:
        raise ValueError(f"links without a joint: {missing}")
    (out / "meshes").mkdir(parents=True, exist_ok=True)
    for old in (out / "meshes").glob("*.stl"):
        old.unlink()
    links_xml, summary = [], {"links": {}, "parts": len(insts), "dropped": sum(1 for i in insts if not i.link), "missing": sorted(src.missing)}
    order = [root] + [n for n in cfg["links"] if n != root]
    mj_cfg = cfg.get("mjcf")
    mj_visuals, mj_hull = {}, {}                                # link -> [(mesh file, rgba)], link -> triangles that make its collision hull
    for name in order:
        vis = []
        cols = geom.get(name, {})
        piv = pivots[name]
        total = 0
        lo2 = [1e9] * 3
        hi2 = [-1e9] * 3
        for col, tris in sorted(cols.items(), key=lambda kv: -len(kv[1])):
            local = []
            for t in tris:
                w = [world(p) for p in t]
                local.append(tuple((q[0] - piv[0], q[1] - piv[1], q[2] - piv[2]) for q in w))
                for q in w:
                    for i in range(3):
                        lo2[i], hi2[i] = min(lo2[i], q[i]), max(hi2[i], q[i])
            r, g, b, a = library.rgba(col)
            fn = f"meshes/{name}_c{col}.stl"
            write_stl(out / fn, local)
            total += len(local)
            if len(local) >= 4:                                 # MuJoCo takes every mesh's convex hull, which needs a volume (a lone triangle fails)
                mj_visuals.setdefault(name, []).append((fn, (r, g, b, a)))
            if not mj_cfg or col not in mj_cfg.get("visual_only_colours", []):
                mj_hull.setdefault(name, []).extend(local)
            vis.append(f'    <visual>\n      <origin xyz="0 0 0" rpy="0 0 0"/>\n      <geometry><mesh filename="{fn}"/></geometry>\n'
                       f'      <material name="{name}_c{col}"><color rgba="{r:.3f} {g:.3f} {b:.3f} {a:.3f}"/></material>\n    </visual>\n')
        links_xml.append(f'  <link name="{name}">\n{"".join(vis)}  </link>\n')
        summary["links"][name] = {"parts": n_parts.get(name, 0), "triangles": total, "colours": len(cols),
                                  "bbox_m": [round(h - l, 4) for l, h in zip(lo2, hi2)] if total else None}
    joints_xml = []
    for j in cfg.get("joints", []):
        par, ch = pivots[j["parent"]], pivots[j["child"]]
        o = [ch[i] - par[i] for i in range(3)]
        ax = axes[j["name"]]
        lim = ""
        if j["type"] == "revolute":
            lo_, hi_ = j["limit"]
            lim = f'\n    <limit lower="{lo_:.6f}" upper="{hi_:.6f}" effort="1" velocity="10"/>'
        joints_xml.append(f'  <joint name="{j["name"]}" type="{j["type"]}">\n    <parent link="{j["parent"]}"/><child link="{j["child"]}"/>\n'
                          f'    <origin xyz="{o[0]:.6f} {o[1]:.6f} {o[2]:.6f}" rpy="0 0 0"/>\n    <axis xyz="{ax[0]:.6f} {ax[1]:.6f} {ax[2]:.6f}"/>{lim}\n  </joint>\n')
    (out / "robot.urdf").write_text(f'<?xml version="1.0"?>\n<!-- Generated by robots/ldraw/from_ldraw.py from {cfg["source"]}; do not edit. -->\n'
                                    f'<robot name="{cfg.get("name", folder.name)}">\n{"".join(links_xml)}{"".join(joints_xml)}</robot>\n')
    if mj_cfg:
        sites = [(t["name"], t.get("link", root), *place(t, f"site {t['name']}")) for t in mj_cfg.get("sites", [])]
        summary["mjcf"] = write_mjcf(cfg, folder.name, out, order, pivots, axes, mj_visuals, mj_hull, stand_z, sites)
    summary["stand_z"] = round(stand_z, 4)
    summary["size_m"] = [round(max(p[i] for p in map(world, allpts)) - min(p[i] for p in map(world, allpts)), 4) for i in range(3)]
    return summary


def tree(folder: Path, library: Library | None = None, log=print) -> None:
    """Print every part: its link, its place, its path. For writing kinematics.json."""
    folder = Path(folder)
    cfg = json.loads((folder / "kinematics.json").read_text())
    library = library or Library(DEFAULT_LIBRARY)
    src = Source(folder / cfg["source"], library, cfg.get("entry"), cfg.get("detail", "low"))
    src.missing = set()
    insts = list(walk(src))
    try:
        assign(cfg, insts)
    except ValueError:
        pass
    for i in insts:
        m = i.matrix
        steps = " > ".join(f"{f}:{no}" for f, no in i.path)
        lines = library.index.get(i.file)
        what = lines.read_text(errors="replace").splitlines()[0][2:42] if lines else ""
        log(f"{i.link if i.link is not None else '?':10} {i.part:12} c{i.colour:<4} ({m[3]:8.1f} {m[7]:8.1f} {m[11]:8.1f})  {what:40}  {steps}")


def main(argv: list) -> int:
    lib = DEFAULT_LIBRARY
    if "--library" in argv:
        k = argv.index("--library")
        lib = Path(argv[k + 1]).expanduser()
        del argv[k:k + 2]
    show = "--tree" in argv
    argv = [a for a in argv if a != "--tree"]
    if not argv:
        print(__doc__)
        return 2
    library = Library(lib)
    for name in argv:
        folder = Path(name) if Path(name).is_dir() else HERE.parent / name
        if show:
            tree(folder, library)
            continue
        s = build(folder, library)
        print(f"{folder.name}: {s['parts']} parts ({s['dropped']} dropped), size {s['size_m']} m, stand_z {s['stand_z']} m, "
              f"missing {s['missing'] or 'none'}")
        for n, v in s["links"].items():
            print(f"  {n:16} parts {v['parts']:4} triangles {v['triangles']:7} colours {v['colours']:2} bbox {v['bbox_m']}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
