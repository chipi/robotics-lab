"""`GET .../tightest`: the run's tightest point (the replay's stage 5), `observatory clearance` for one run against the truth the clearance route
reads: where the truth came nearest an obstacle, the room there split into the plan's clearance, the following and the localization, the errors
there, and their 95th percentiles near obstacles; kept until the run's files or the layout's change. On the real-run fixtures (tests/fixtures/realruns).
Run: cd apps/observatory && uv run python tests/test_tightest_route.py"""

import os
import shutil
import tempfile
from pathlib import Path

from helpers import Checks, catalog, get, serve
from observatory import anomalies as A, clearance, server
from runfile import keys, mcapio

check = Checks("TIGHTEST_ROUTE")
FIXTURES = Path(__file__).resolve().parent / "fixtures" / "realruns" / "data"
CH3 = "duck/ch3-s2/run-20261202-162935"
TOUCH = "duck/ch31-s304-probe-4d212a/run-20261204-172459"

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    shutil.copytree(FIXTURES, data)
    scene = data / "scenes" / "ch3-s2" / "scene.json"
    cat = catalog(data)
    cat.scan()
    httpd, base = serve(cat, follow=False)
    api = lambda path_: get(base, f"/api/v1/runs/{path_}")       # noqa: E731

    status, got, _ = api(f"{CH3}/tightest")
    tp = got.get("tightest") or {}
    check("the route answers for a run with its scene file, read against it", status == 200 and got.get("available") is True
          and got.get("layouts") == [str(scene)], (status, got))
    whole = A.Run(mcapio.read(keys.run_dir(data, CH3), keep_raw=True))
    ref = clearance.measure(whole, A.Truth.from_layouts(A.scene_layout(data, whole.run)[1]))
    check("must fail: it is what `observatory clearance` measures: the tightest point and the near ticks' percentiles",
          tp == ref["tightest"] and got.get("near") == ref["near"], (tp, ref["tightest"]))
    check("ch3-s2: 0.0582 m from box at 44.058 s (the control: the near miss the lane marks)",
          (tp.get("t"), tp.get("clearance_m"), tp.get("obstacle")) == (44.058, 0.0582, "box"), tp)
    s = tp.get("split") or {}
    check("the split adds up: the plan's clearance less the following and the localization is the truth's (to the rounding)",
          None not in (s.get("plan_m"), s.get("following_m"), s.get("localization_m"))
          and abs(s["plan_m"] - s["following_m"] - s["localization_m"] - s["truth_m"]) <= 2e-4 and s["truth_m"] == tp["clearance_m"], s)
    line = api(f"{CH3}/clearance")[1]
    k = min(range(len(line["clearance_m"])), key=lambda i: line["clearance_m"][i])
    check("must fail: the clearance lane's minimum is the same point (its time, its clearance, its obstacle)",
          (line["t"][k], line["clearance_m"][k], line["obstacles"][line["obstacle"][k]]) == (tp.get("t"), tp.get("clearance_m"), tp.get("obstacle")),
          (line["t"][k], line["clearance_m"][k]))

    touch = api(f"{TOUCH}/tightest")[1]
    t2 = touch.get("tightest") or {}
    check("the touch run: no plan in force at its tightest point, so no plan's clearance, following or cross-track (null, not 0)",
          touch.get("available") is True and t2.get("cross_track_m") is None and t2["split"]["plan_m"] is None and t2["split"]["following_m"] is None, t2)

    # ---- kept: one answer per run, until the run's files or the layout's change ------------------------------------------------------
    kept = server._tight[CH3][1]
    api(f"{CH3}/tightest")
    check("must fail: asked again, the kept answer is given (the run not read again)", server._tight[CH3][1] is kept)
    st = scene.stat()
    os.utime(scene, ns=(st.st_atime_ns, st.st_mtime_ns + 10**9))
    again = api(f"{CH3}/tightest")[1]
    check("must fail: a rewritten scene file is read again", server._tight[CH3][1] is not kept and again.get("tightest") == tp)

    # ---- not available ---------------------------------------------------------------------------------------------------------------
    scene.unlink()
    gone = api(f"{CH3}/tightest")[1]
    check("must fail: without the scene file there is no layout: not available, with the reason", gone.get("available") is False
          and gone.get("why") and "tightest" not in gone, gone)
    check("a run that does not exist is a 404", api("duck/ch3-s2/run-nope/tightest")[0] == 404)
    httpd.shutdown()

check.done()
