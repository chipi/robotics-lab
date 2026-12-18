#!/usr/bin/env python3
"""One-off: a machine's profile store from profile_version 3 to 4 (RFC-0044 step 2, ADR-0034 decision 2). Not a reader: runfile reads version 4
only. Delete this script, and its test, when every store is converted.

    python3 scripts/convert_profiles_v4.py --store <state>/profiles              # a dry run: prints what it would change, writes nothing
    python3 scripts/convert_profiles_v4.py --store <state>/profiles --apply      # copies the store to <store>.before-v4, then converts

`<state>/profiles/<robot>/N.json` are whole profiles and `<robot>/current` names one (runfile/profilestore.py). A version 3 file gets
`profile_version` 4 and a `provenance` for every number of every block with `measured` (RFC-0044 section 4.1): `assumed`, except a value
Mission Control's calibration keep wrote (a `variants.<environment>.localisation.odometry` whose `measured` line is the keep's), which
keeps its kind: `real-measured` in the `real` variant, `sim-measured` in `sim` (RFC-0044 section 11, decision 4). A version 4 file is left
as it is (run twice, the second run changes nothing). All or nothing: every file is converted in memory and validated first, and a store
the script does not understand (a stray file, a `current` naming no version, a file that is not a profile in version 3 or 4, a converted
file that does not validate) is refused with nothing written. A version's checksum changes with it (the checksum covers the text)."""

from __future__ import annotations

import argparse
import copy
import json
import os
import re
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "libs" / "runfile" / "src"))
from runfile.profile import (META, PROVENANCE, SCHEMA, SENSOR_KINDS, TERM, FormatError, Sensors, Terms, counted,   # noqa: E402
                             validate_profile)

FROM, TO = 3, 4
KEEP = re.compile(r"^\d{4}-\d{2}-\d{2}, Mission Control's calibration procedure odometry_scale")
KEPT = ("scale", "by_speed")        # what the keep writes under localisation.odometry


class Refused(ValueError):
    """The store, or one file of it, is not one this script converts."""


def blocks(raw: dict):
    """(path, block, schema) of every dict that carries or may carry `provenance`: each block of the base and of every variant, the sensors
    entries and the error-budget terms among them, nested blocks with their own `measured` included. A variant's sensor entry takes its kind
    from the base's entry of that id."""
    def walk(node, schema, path, base_sensors=None):
        if isinstance(schema, Terms):
            for name, t in node.items():
                if isinstance(t, dict):
                    yield path + (name,), t, TERM
            return
        if isinstance(schema, Sensors):
            for sid, s in node.items():
                if isinstance(s, dict):
                    merged = {**((base_sensors or {}).get(sid) or {}), **s}
                    sub = schema.entry(sid, merged)
                    yield from walk(s, sub, path + (sid,))
            return
        if not isinstance(node, dict) or not isinstance(schema, dict):
            return
        yield path, node, schema
        for k, v in node.items():
            sub = schema.get(k) if k not in META and k != PROVENANCE else None
            if isinstance(sub, dict) and isinstance(v, dict):
                yield from walk(v, sub, path + (k,), base_sensors)

    for k, v in raw.items():
        if k in SCHEMA and k != "variants":
            yield from walk(v, SCHEMA[k], (k,))
    for env, over in (raw.get("variants") or {}).items():
        for k, v in (over or {}).items():
            if k in SCHEMA:
                yield from ((("variants", env) + p, b, s) for p, b, s in walk(v, SCHEMA[k], (k,), (raw.get("sensors") or {})))


def kept_by_the_keep(path: tuple, block: dict) -> bool:
    return (path[0] == "variants" and path[2:] == ("localisation", "odometry") and isinstance(block.get("measured"), str)
            and bool(KEEP.match(block["measured"])))


def upgrade(raw) -> tuple[dict, list]:
    """(the profile in version 4, what was done: [(path, key, kind)]). A version 4 profile is returned as it is, with nothing done."""
    if not isinstance(raw, dict) or isinstance(raw.get("profile_version"), bool) or raw.get("profile_version") not in (FROM, TO):
        raise Refused(f"profile_version is {raw.get('profile_version')!r} (or not a profile): only versions {FROM} and {TO} are converted"
                      if isinstance(raw, dict) else "not a profile (not an object)")
    if raw["profile_version"] == TO:
        try:
            validate_profile(raw)
        except FormatError as e:
            raise Refused(f"version {TO}, but not valid: {e}") from None
        return raw, []
    out, done = copy.deepcopy(raw), []
    out["profile_version"] = TO
    for path, block, schema in blocks(out):
        if "measured" not in block or PROVENANCE in block:
            continue
        env = path[1] if path[0] == "variants" else None
        kept = kept_by_the_keep(path, block)
        prov = {}
        for key in counted(block, schema):
            kind = ("real-measured" if env == "real" else "sim-measured") if kept and key in KEPT else "assumed"
            prov[key] = kind
            done.append(("/".join(path), key, kind))
        if prov:
            block[PROVENANCE] = prov
    try:
        validate_profile(out)
    except FormatError as e:
        raise Refused(f"converted to version {TO}, but it does not validate: {e}") from None
    return out, done


def plan(root: Path) -> list:
    """[(file, robot, text-or-None, done)]: every version file of the store, converted in memory (text None: already version 4).
    Refuses the whole store at the first thing it does not understand."""
    root = Path(root)
    if not root.is_dir():
        raise Refused(f"{root}: not a folder (a profile store is <state>/profiles)")
    out = []
    for robot in sorted(root.iterdir()):
        if not robot.is_dir() or robot.name.startswith("."):
            raise Refused(f"{robot}: not a robot's folder (a store holds <robot>/N.json and <robot>/current only)")
        versions = {}
        for f in sorted(robot.iterdir()):
            if f.name == "current":
                continue
            if not (f.is_file() and f.suffix == ".json" and f.stem.isdigit()):
                raise Refused(f"{f}: not a version file (<robot>/N.json) or `current`")
            versions[int(f.stem)] = f
        cur = robot / "current"
        if cur.exists():
            text = cur.read_text().strip()
            if not text.isdigit() or int(text) not in versions:
                raise Refused(f"{cur}: holds {text!r}, which names no version file here")
        elif versions:
            raise Refused(f"{robot}: version files and no `current`")
        for n, f in sorted(versions.items()):
            try:
                raw = json.loads(f.read_text())
            except json.JSONDecodeError as e:
                raise Refused(f"{f}: not JSON ({e})") from None
            try:
                new, done = upgrade(raw)
            except Refused as e:
                raise Refused(f"{f}: {e}") from None
            out.append((f, robot.name, None if not done and raw.get("profile_version") == TO else json.dumps(new, indent=1, ensure_ascii=False), done))
    return out


def report(items: list, apply: bool) -> list:
    lines = []
    for f, robot, text, done in items:
        if text is None:
            lines.append(f"unchanged  {robot}/{f.name}: already version {TO}")
            continue
        kinds = {}
        for _, _, kind in done:
            kinds[kind] = kinds.get(kind, 0) + 1
        what = ", ".join(f"{n} {k}" for k, n in sorted(kinds.items())) or "no number in a block with `measured`"
        lines.append(f"{'converted' if apply else 'would convert'}  {robot}/{f.name}: version {FROM} -> {TO}, provenance entries: {what}")
        for path, key, kind in done:
            if kind != "assumed":
                lines.append(f"    {path}.provenance.{key} = {kind}   (the calibration keep's value)")
    return lines


def convert(root: Path, apply: bool = False) -> list:
    """The lines to print. With `apply`: the store is copied to <store>.before-v4 (refused if that exists), then each file written whole or not
    at all. Without it nothing is written."""
    root = Path(root)
    items = plan(root)
    todo = [i for i in items if i[2] is not None]
    if apply and todo:
        backup = root.with_name(root.name + ".before-v4")
        if backup.exists():
            raise Refused(f"{backup}: exists; the store's copy from an earlier run (move it away, or the store is already converted)")
        shutil.copytree(root, backup, symlinks=True)
        for f, _, text, _ in todo:
            tmp = f.with_name(f".{f.name}.tmp")
            tmp.write_text(text)
            os.replace(tmp, f)
    lines = report(items, apply)
    if apply and todo:
        lines.append(f"the store before the change: {backup}")
    lines.append(f"{len(todo)} of {len(items)} version files {'converted' if apply else 'to convert (a dry run: nothing written; add --apply)'}")
    return lines


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--store", required=True, help="the profile store: <installation state>/profiles")
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="print what would change, write nothing (the default)")
    mode.add_argument("--apply", action="store_true", help="copy the store to <store>.before-v4, then convert it")
    args = ap.parse_args(argv)
    try:
        for line in convert(Path(args.store).expanduser(), apply=args.apply):
            print(line)
    except Refused as e:
        print(f"REFUSED, nothing written: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
