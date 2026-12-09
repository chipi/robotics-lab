"""Fixture maps for the prior map's tests: a PGM + YAML pair written from rows of "#" (occupied), "." (free) and "?" (unknown), the top row
first as an image has it, with map_saver's pixel values (0, 254, 205) and its thresholds."""

from pathlib import Path

PIXEL = {"#": 0, ".": 254, "?": 205}


def write_map(folder: Path, rows: list, res_m: float = 0.05, origin=(0.0, 0.0), name: str = "m", yaml_extra: str = "") -> Path:
    """The YAML's path; `rows` the picture from its top row, so the grid the reader gives is these rows reversed."""
    folder.mkdir(parents=True, exist_ok=True)
    w, h = len(rows[0]), len(rows)
    assert all(len(r) == w for r in rows), "rows of one width"
    (folder / f"{name}.pgm").write_bytes(f"P5\n{w} {h}\n255\n".encode() + bytes(PIXEL[c] for r in rows for c in r))
    yaml = (f"image: {name}.pgm\nresolution: {res_m}\norigin: [{origin[0]}, {origin[1]}, 0.0]\nnegate: 0\noccupied_thresh: 0.65\n"
            f"free_thresh: 0.196\n{yaml_extra}")
    (folder / f"{name}.yaml").write_text(yaml)
    return folder / f"{name}.yaml"


def at(grid: dict, x: float, y: float) -> str:
    """The state of the grid's cell holding the point (x, y); "?" outside the grid."""
    ix, iy = int((x - grid["origin"][0]) // grid["res_m"]), int((y - grid["origin"][1]) // grid["res_m"])
    if not (0 <= ix < grid["width"] and 0 <= iy < grid["height"]):
        return "?"
    return grid["cells"][iy * grid["width"] + ix]
