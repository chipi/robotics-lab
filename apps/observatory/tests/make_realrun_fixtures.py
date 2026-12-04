"""Cut the real-run fixtures (docs/wip/TEST-FIXTURES.md): whole runs from the simulator, trimmed to the channels the found anomalies and the
map's pins read (no depth frames or signals), with the run's own scene file. Run once, by hand, where the recordings are; the cuts are
committed, this script is how they were made. Read-only on the sources. It checks its own cut: the anomalies and tightest point routes answer the
same on the trimmed run as on the whole one, else it stops.

    cd apps/observatory && uv run python tests/make_realrun_fixtures.py [DATA]

DATA is the data folder the runs are in (default: the scratch installation's, /work/microduck-nav-runs/r6/scratch/data). What each run is
for is in tests/fixtures/realruns/README.md.
"""

import shutil
import sys
import tempfile
from pathlib import Path

from mcap.reader import make_reader
from mcap.writer import CompressionType, Writer

sys.path.insert(0, str(Path(__file__).resolve().parent))
from helpers import catalog, get, serve  # noqa: E402

OUT = Path(__file__).resolve().parent / "fixtures" / "realruns" / "data"
DATA = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/work/microduck-nav-runs/r6/scratch/data")
RUNS = ["duck/ch24-s2/run-20261202-150710", "duck/ch3-s2/run-20261202-162935", "duck/ch31-s304-probe-4d212a/run-20261204-172459"]
KEEP = {"/miniview/run", "/miniview/end", "/miniview/event", "/miniview/segment", "/tf", "/belief/pose", "/truth/pose",
        "/miniview/command", "/miniview/tilt", "/miniview/tick_extra", "/map", "/miniview/memory", "/miniview/plan"}


def cut(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with open(src, "rb") as fh, open(dst, "wb") as out:
        r = make_reader(fh)
        hdr = r.get_header()
        w = Writer(out, use_chunking=True, compression=CompressionType.ZSTD)
        w.start(profile=hdr.profile, library=hdr.library)
        schemas, chans = {}, {}
        for schema, ch, msg in r.iter_messages(log_time_order=False):
            if ch.topic not in KEEP:
                continue
            if ch.id not in chans:
                if schema.id not in schemas:
                    schemas[schema.id] = w.register_schema(schema.name, schema.encoding, schema.data)
                chans[ch.id] = w.register_channel(ch.topic, ch.message_encoding, schemas[schema.id], ch.metadata)
            w.add_message(chans[ch.id], msg.log_time, msg.data, msg.publish_time, msg.sequence)
        w.finish()


def answer(data: Path, key: str) -> dict:
    cat = catalog(data)
    cat.scan()
    httpd, base = serve(cat, follow=False)
    try:
        a = get(base, f"/api/v1/runs/{key}/anomalies")[1]
        tp = get(base, f"/api/v1/runs/{key}/tightest")[1]
    finally:
        httpd.shutdown()
    return {**{k: a.get(k) for k in ("available", "found", "ran", "not_applied", "failed", "why_no_layout")},
            "tightest": tp.get("tightest"), "near": tp.get("near")}


if __name__ == "__main__":
    for key in RUNS:
        robot, scene, run = key.split("/")
        src = DATA / "runs" / key / "run.mcap"
        dst = OUT / "runs" / key / "run.mcap"
        cut(src, dst)
        (OUT / "scenes" / scene).mkdir(parents=True, exist_ok=True)
        shutil.copyfile(DATA / "scenes" / scene / "scene.json", OUT / "scenes" / scene / "scene.json")
        with tempfile.TemporaryDirectory() as tmp:
            whole = Path(tmp) / "data"
            shutil.copyfile(src, (whole / "runs" / key).mkdir(parents=True) or whole / "runs" / key / "run.mcap")
            (whole / "scenes" / scene).mkdir(parents=True)
            shutil.copyfile(DATA / "scenes" / scene / "scene.json", whole / "scenes" / scene / "scene.json")
            a, b = answer(whole, key), answer(OUT, key)
        same = a == b
        print(f"{key}: {src.stat().st_size} -> {dst.stat().st_size} B; found {len(a.get('found') or [])}; "
              f"the trimmed run answers the same: {same}")
        if not same:
            print("  differs:", {k: (a[k], b[k]) for k in a if a[k] != b[k]})
            sys.exit(1)
