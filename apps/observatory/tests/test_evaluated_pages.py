"""The evaluator's verdict in the page (the replay's stage 1), in headless Chromium: the Decided tab shows the runner's `evaluated` event as the
evaluator's verdict (PASS, FAIL or NO VERDICT, with each failed rule), labelled apart from the navigator's; under it the contacts the run was
evaluated by (each a click to its time, the deepest marked, the ones not listed counted) or why they were not checked, and the truth the evaluator
had (the run's evaluator_truth); an invariant shows its rule. A run recorded before these fields shows its text as before.
Run: cd apps/observatory && uv run python tests/test_evaluated_pages.py"""

import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

from helpers import Checks, boot, catalog, get, run_record, serve, tick
from observatory.shots import launch
from runfile import keys, mcapio

check = Checks("EVALUATED PAGES")
SCENE = {"id": "empty-floor", "name": "Empty floor", "kind": "test", "bounds": [-1, 3, -1.5, 1.5], "boxes": [], "hazards": []}
CONTACTS = [{"t": 1.42, "truth_t": 101.42, "part": "foot_l", "obstacle": "sofa", "depth_m": 0.0042, "by": "mujoco"},
            {"t": 2.31, "truth_t": 102.31, "part": "head", "obstacle": "door_left", "depth_m": 0.0187, "by": "mujoco", "deepest": True},
            {"t": None, "truth_t": 99.0, "part": "foot_r", "obstacle": "wall_n", "depth_m": 0.001, "by": "mujoco"}]
FAILED = ["never reached the goal", "touched sofa"]


def evaluated(t, raw, text):
    return (t, "event", {"kind": "evaluated", "text": f"evaluated {text}", "notable": True, "t_src": None, "raw": {"why": text, **raw}})


def records(*events, end=None):
    out = [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]})] + [tick(round(1.0 + 0.1 * k, 3), 0.05 * k, depth=[]) for k in range(30)]
    return sorted(out + list(events) + [(3.95, "end", end or {"verdict": "timeout"})], key=lambda r: r[0])


FAIL_RUN = records((2.0, "event", {"kind": "invariant", "text": "invariant the trunk fell to 0.08 m", "notable": True, "t_src": None,
                                   "raw": {"rule": "fallen", "why": "the trunk fell to 0.08 m"}}),
                   evaluated(3.9, {"pass": False, "failed": FAILED, "no_verdict": None, "contacts_checked": True, "contacts_by": "mujoco",
                                "contacts": CONTACTS, "contacts_omitted": 7}, "; ".join(FAILED)))
LOW_RUN = records(evaluated(3.9, {"pass": None, "failed": FAILED, "no_verdict": "rtf_low: 0.8 under 0.95", "contacts_checked": False,
                               "contacts_by": "none", "contacts_why": "the host has no contact source"}, "NO VERDICT, rtf_low: 0.8 under 0.95"))
OLD_RUN = records(evaluated(3.9, {}, "never reached the goal"))
ITEM5_RUN = records(evaluated(3.9, {"contacts_checked": True, "contacts_by": "mujoco",       # item 5's runs: the contacts, no verdict fields
                                 "contacts": [{"t": "nan", "truth_t": 99.0, "part": "foot_r", "obstacle": "wall_n", "depth_m": None, "by": "mujoco"}]},
                            "never reached the goal"))
TRUTH = {"available": True, "reason": None, "unenforced": ["max_tilt", "min_clearance"]}
EV = lambda t, kind, **d: (t, "event", {"kind": kind, "text": f"{kind} at {t}", "notable": True, "t_src": None, **d})      # noqa: E731
KINDS_RUN = records(EV(1.2, "area", area={"name": "hall", "polygon": [[0, 0], [1, 0], [1, 1]]}), EV(1.3, "site", site={"areas": ["hall"]}),
                    EV(1.4, "room", room="kitchen", votes={"kitchen": 3}), EV(1.5, "turn", decision={"rule": "turn_left", "reason": "left is open", "values": {"gap_m": 0.5}}),
                    EV(1.6, "anomaly", raw={}), EV(1.7, "anomaly", raw={"anomaly": "slip", "severity": "warn", "other": 1}),
                    EV(1.8, "evaluated", raw={}), EV(1.9, "invariant", raw={"rule": "fallen", "why": "down"}), EV(2.0, "area"),
                    # ADR-0033: a contact's enter and exit, an invariant that is not the run's first, the evaluated event's minima
                    EV(2.1, "contact", raw={"phase": "enter", "t": 2.1, "truth_t": 99.1, "part": "foot_l", "obstacle": "sofa", "depth_m": 0.002,
                                            "by": "simulator", "truth": [0.5, 0.1], "pos": [0.6, 0.12, 0.03]}),
                    EV(2.3, "contact", raw={"phase": "exit", "t": 2.3, "truth_t": 99.3, "part": "foot_l", "obstacle": "sofa", "by": "simulator",
                                            "deepest_m": 0.004, "deepest_t": 99.2, "deep_pos": [0.61, 0.12, 0.02], "steps": 40, "duration_s": 0.2}),
                    EV(2.4, "invariant", raw={"rule": "bounds", "why": "out", "first": False}),
                    EV(2.5, "evaluated", raw={"why": "x", "min_drop": {"m": 0.05, "truth_t": 99.0, "x": 0.9, "y": 0.0, "t": 2.0},
                                           "lowest_trunk": {"m": 0.1, "truth_t": 99.5, "x": 0.0, "y": 0.0, "t": 2.5},
                                           "contact_events_omitted": 3, "invariant_events_omitted": 1}),
                    end={"verdict": "timeout", "truth_copy": {"ticks": 30, "paired": 29, "unpaired": 1, "max_gap_ms": 40.0, "max_gap_t": 2.2}})


def make_run(data, key, records, started_at_ns, **fields):
    """helpers.make_run with the runner's own run-record fields (evaluator_truth), which new_run does not take."""
    rec = mcapio.Recorder(keys.run_dir(data, key), dict(run_record(key, started_at_ns=started_at_ns), **fields))
    for r in records:
        rec.add(*r)
    return rec.close()

with tempfile.TemporaryDirectory() as tmp:
    data = Path(tmp) / "data"
    cat = catalog(data)
    cat.put_scene(SCENE)
    make_run(data, "duck/empty-floor/fail1", FAIL_RUN, started_at_ns=1_800_000_000 * 10**9, evaluator_truth=TRUTH)
    make_run(data, "duck/empty-floor/low1", LOW_RUN, started_at_ns=1_700_000_000 * 10**9, evaluator_truth={"available": False, "reason": "the host reads no truth (h.json)", "unenforced": []})
    make_run(data, "duck/empty-floor/old1", OLD_RUN, started_at_ns=1_600_000_000 * 10**9)
    make_run(data, "duck/empty-floor/item5", ITEM5_RUN, started_at_ns=1_500_000_000 * 10**9)
    make_run(data, "duck/empty-floor/truth1", records(), started_at_ns=1_400_000_000 * 10**9, evaluator_truth=TRUTH)      # truth, no evaluated event
    make_run(data, "duck/empty-floor/kinds1", KINDS_RUN, started_at_ns=1_300_000_000 * 10**9)
    make_run(data, "duck/empty-floor/pass1", records(evaluated(3.9, {"pass": True, "failed": [], "no_verdict": None}, "reached the goal"),
                                                     end={"verdict": "ended"}), started_at_ns=1_200_000_000 * 10**9)
    make_run(data, "duck/empty-floor/stopped1", records(EV(3.0, "refused", decision={"rule": "refused", "reason": "no room to turn", "values": {"time_s": 2.4}}),
                                                          end={"verdict": "refused"}), started_at_ns=1_100_000_000 * 10**9)      # the refusal at 3.0 s, the goal's 2.4 s
    make_run(data, "duck/empty-floor/stopped2", records(EV(3.0, "refused", decision={"rule": "refused", "reason": "no room to turn", "values": {}}),
                                                          end={"verdict": "refused"}), started_at_ns=1_050_000_000 * 10**9)      # recorded before time_s: the refusal's time from the run's start
    make_run(data, "duck/empty-floor/refused0", [(0.0, "epoch", {"map_to_world": [0.0, 0.0, 0.0]}), (0.0, "end", {"verdict": "refused"})],
             started_at_ns=1_000_000_000 * 10**9)                                                                                    # refused before it moved
    httpd, base = serve(cat, follow=False)

    def ready(page, t=60000):
        page.wait_for_function("window.__ready === true", timeout=t)

    def open_page(b, run):
        page = b.new_context(viewport={"width": 1600, "height": 1000}, color_scheme="dark").new_page()
        page.logs = []
        page.on("console", lambda m: page.logs.append(f"{m.type}: {m.text}") if m.type in ("error", "warning") and "404" not in m.text else None)
        page.on("pageerror", lambda e: page.logs.append(f"pageerror: {e}"))
        boot(page, f"{base}/web/three/#scene=empty-floor&run=duck/empty-floor/{run}&view=top", "window.miniview !== undefined", 30000)
        ready(page)
        page.wait_for_function(f"window.miniview.state().run?.endsWith('{run}')", timeout=30000)
        page.click("#tabDecided")
        return page

    ROWS = "[...document.querySelectorAll('#inspBody .dec')].map((r) => [r.querySelector('.dr').textContent, r.querySelector('.dw')?.textContent ?? ''])"
    TEXT = "document.querySelector('#inspBody .devaluator')?.textContent ?? ''"

    with sync_playwright() as p:
        b = launch(p)
        page = open_page(b, "fail1")
        rows = page.evaluate(ROWS)
        check("must fail: the evaluator's verdict is its own row, FAIL, labelled apart from the navigator's, both above the decisions",
              [r[0] for r in rows] == ["evaluator's verdict", "navigator's verdict", "invariant"] and "FAIL" in rows[0][1] and rows[1][1].endswith("timeout"), rows)
        fails = page.evaluate("[...document.querySelectorAll('#inspBody .dec.evaluated .dfail li')].map((l) => l.textContent)")
        check("must fail: each failed rule is listed apart", fails == FAILED, fails)
        check("the verdict's badge says its status with a glyph and a word", page.evaluate(
            "(() => { const b = document.querySelector('#inspBody .dec.evaluated .ui-badge'); return [b.dataset.status, b.querySelector('.ui-word').textContent]; })()")
              == ["error", "FAIL"])
        check("the invariant shows its why and its rule", "the trunk fell to 0.08 m" in rows[2][1]
              and "rule fallen" in page.evaluate("document.querySelector('#inspBody .dlist .dec').textContent"), rows[2])
        cs = page.evaluate("[...document.querySelectorAll('#inspBody .dcontacts tbody tr')].map((r) => [r.dataset.ct ?? null, r.className, r.textContent])")
        check("must fail: the contacts are listed with their time, part, obstacle and depth; the deepest marked",
              [c[0] for c in cs] == ["1.42", "2.31", None] and "foot_l" in cs[0][2] and "sofa" in cs[0][2] and "4.2 mm" in cs[0][2]
              and "deepest" in cs[1][1] and "deepest" in cs[1][2] and "18.7 mm" in cs[1][2] and "—" in cs[2][2], cs)
        txt = page.evaluate(TEXT)
        check("how many were listed and how many were not, and by what", "Contacts, by mujoco: 3 listed, 7 more not listed" in txt, txt)
        check("must fail: the truth the evaluator had, and what was asked for and not enforced",
              "Evaluated with the simulator's truth" in txt and "Asked for, not enforced: max_tilt, min_clearance" in txt, txt)
        page.click("#inspBody .dcontacts tr[data-ct='2.31']")
        try:                                   # whether the click seeks is the check's to say
            page.wait_for_function("Math.abs(window.miniview.state().t - 2.31) < 1e-6", timeout=5000)
        except Exception:
            pass
        check("must fail: a click on a contact seeks to its time", abs(page.evaluate("window.miniview.state().t") - 2.31) < 1e-6)
        page.click("#inspBody .dcontacts tr:not([data-ct])")
        check("a contact with no run time is not a link: a click leaves the playhead", abs(page.evaluate("window.miniview.state().t") - 2.31) < 1e-6)
        check("the playhead mark stays on the Decided rows (a contact is not one): at 2.31 s it is the invariant's",
              page.evaluate("window.miniview.state().decided") == {"n": 2, "now": 2.0}, page.evaluate("window.miniview.state().decided"))
        check("no console error", not page.logs, page.logs)

        low = open_page(b, "low1")
        rows = low.evaluate(ROWS)
        fails = low.evaluate("[...document.querySelectorAll('#inspBody .dec.evaluated .dfail li')].map((l) => l.textContent)")
        check("no verdict: NO VERDICT and its reason; the rules it broke still listed, under their own heading, not as a FAIL",
              "NO VERDICT" in rows[0][1] and "rtf_low: 0.8 under 0.95" in rows[0][1] and "FAIL" not in rows[0][1] and fails == FAILED
              and "no verdict, so not a FAIL" in low.evaluate("document.querySelector('#inspBody .dec.evaluated').textContent"), (rows, fails))
        txt = low.evaluate(TEXT)
        check("contacts not checked say why; a host with no truth says so",
              "Contacts not checked (none): the host has no contact source" in txt and "No truth: the host reads no truth (h.json)" in txt, txt)

        old = open_page(b, "old1")
        rows = old.evaluate(ROWS)
        check("a run recorded before the verdict's fields: its evaluated row shows its text, the end row is `verdict`",
              [[r[0], r[1].replace("▲", "")] for r in rows] == [["evaluated", "never reached the goal"], ["verdict", "timeout"]] and not old.evaluate(TEXT), rows)
        i5 = open_page(b, "item5")
        rows, txt = i5.evaluate(ROWS), i5.evaluate(TEXT)
        cs = i5.evaluate("[...document.querySelectorAll('#inspBody .dcontacts tbody tr')].map((r) => [r.dataset.ct ?? null, r.textContent])")
        check("must fail: item 5's run (contacts, no verdict fields): its text row, `verdict`, and the contacts under it",
              [[r[0], r[1].replace("▲", "")] for r in rows] == [["evaluated", "never reached the goal"], ["verdict", "timeout"]] and "Contacts, by mujoco: 1 listed" in txt, (rows, txt))
        check("a contact whose time is not a number (\"nan\") or whose depth is missing is drawn with a dash, not a link, and breaks nothing",
              cs == [[None, "—foot_rwall_n—"]] and not i5.logs, (cs, i5.logs))
        check("no console error on the other runs", not low.logs and not old.logs, low.logs + old.logs)

        tr = open_page(b, "truth1")
        check("must fail: a run with the evaluator's truth and no event says so, and shows its verdict and the truth after it",
              [[r[0], r[1].replace("▲", "")] for r in tr.evaluate(ROWS)] == [["verdict", "timeout"]] and "Evaluated with the simulator's truth" in tr.evaluate(TEXT)
              and "Nothing decided yet." in tr.evaluate("document.querySelector('#inspBody .decided').textContent")
              and tr.evaluate("document.querySelector('#inspBody .devaluator').previousElementSibling.matches('.dec')"),
              (tr.evaluate(ROWS), tr.evaluate(TEXT)))
        nav = page.evaluate("(() => { const r = document.querySelector('#inspBody .dec.verdict'), e = document.createElement('i'); e.style.color = 'var(--status-error)';"
                            " document.body.append(e); const err = getComputedStyle(e).color; e.remove();"
                            " return r && { title: getComputedStyle(r.querySelector('.dr')).color, err, status: r.querySelector('.ui-badge')?.dataset.status }; })()")
        check("must fail: the navigator's verdict is not drawn in the error colour (timeout: its badge says its own tone)",
              bool(nav) and nav["title"] != nav["err"] and nav["status"] not in (None, "error"), nav)
        kp = open_page(b, "kinds1")       # its site lists areas by name with no outline: it must still open
        meas = kp.evaluate("[...document.querySelectorAll('#inspBody .devaluator .dsub')].map((d) => [d.textContent, d.dataset.ct ?? null])")
        check("must fail: the evaluator's lowest trunk and drop margin are shown, each with its moment, and the truth copy's gaps (ADR-0033)",
              ["Lowest trunk: 0.100 m at 2.50 s", "2.5"] in meas and ["Drop margin: 0.050 m at 2.00 s", "2"] in meas
              and ["Truth copy: 1 of 30 ticks without a truth sample, largest gap 40 ms at 2.20 s", None] in meas, meas)
        kp.click("#inspBody .dmeas[data-ct='2.5']")
        try:
            kp.wait_for_function("Math.abs(window.miniview.state().t - 2.5) < 1e-6", timeout=5000)
        except Exception:
            pass
        check("must fail: a click on the lowest trunk goes to its moment", abs(kp.evaluate("window.miniview.state().t") - 2.5) < 1e-6, kp.evaluate("window.miniview.state().t"))
        check("... and no console error", not kp.logs, kp.logs)
        check("a FAIL lists its rules with no heading (the heading is a no-verdict's)", not page.evaluate("document.querySelector('#inspBody .dec.evaluated .dsub')"))

        # the live path: an event pushed after the page opened (runstore.eventOf) is the event the run's summary has (store.apply), every kind
        for run in ("fail1", "kinds1"):
            recs = [dict(d, t=t) for t, kind, d in mcapio.read(keys.run_dir(data, f"duck/empty-floor/{run}")) if kind == "event"]
            summary = get(base, f"/api/v1/runs/duck/empty-floor/{run}")[1]["events"]
            live = page.evaluate("(recs) => import('/web/shell/runstore.js').then((m) => recs.map(m.eventOf))", recs)
            check(f"must fail: every event of {run} pushed live is the summary's event (area, site, room, a decision, an anomaly with and without "
                  "its record, the evaluator's)", live == summary and len(live) == len(recs) and len(live) >= 2, [(a, b) for a, b in zip(live, summary) if a != b] or live)
        kinds = [e for e in get(base, "/api/v1/runs/duck/empty-floor/kinds1")[1]["events"] if e["kind"] in ("contact", "invariant", "evaluated")]
        check("must fail: a contact, an invariant's `first` and the evaluated minima reach the page (ADR-0033)",
              [e["kind"] for e in kinds][-4:] == ["contact", "contact", "invariant", "evaluated"] and kinds[-4]["contact"]["pos"] == [0.6, 0.12, 0.03]
              and kinds[-2]["invariant"]["first"] is False and kinds[-1]["evaluated"]["min_drop"]["t"] == 2.0, kinds[-4:])
        end = [d for _, kind, d in mcapio.read(keys.run_dir(data, "duck/empty-floor/kinds1")) if kind == "end"][-1]
        live_copy = page.evaluate("""(end) => import('/web/shell/runstore.js').then((m) => {
            const s = new m.RunStore({ json: () => null, onRecord: () => {} });
            s.run = { status: 'live', verdict: 'live', events: [], streams: [], t0: 0, t1: 0 }; s.fr = s._frames();
            s._apply('end', end); return s.run.truth_copy ?? null; })""", end)
        summary_copy = get(base, "/api/v1/runs/duck/empty-floor/kinds1")[1].get("truth_copy")
        check("must fail: the end's truth copy figures are the run's, live as in the summary", live_copy == summary_copy
              and (summary_copy or {}).get("unpaired") == 1, (live_copy, summary_copy))

        # a focused Decided row keeps the focus when the list is rebuilt (a live event, a time step with a selection), else Space plays
        page.evaluate("window.miniview.setTime(1.0)")
        page.focus("#inspBody .dc[data-ct]")
        before = page.evaluate("[...document.querySelectorAll('#inspBody [tabindex=\"0\"]')].indexOf(document.activeElement)")
        page.evaluate("window.miniview.setVisible('events', true)")
        check("must fail: a focused Decided row keeps the focus when the list is rebuilt", before >= 0 and page.evaluate(
            "[...document.querySelectorAll('#inspBody [tabindex=\"0\"]')].indexOf(document.activeElement)") == before, before)
        # the run's badge is the evaluator's verdict where the run has one (STABILIZE-E, E1b: every challenge run's navigator ends
        # `ended`, so the badge said `ended` for a run that failed); the navigator's word is in its tooltip, and stays the badge of a run
        # recorded before the verdict's fields
        BADGE = "(() => { const b = document.querySelector('#runVerdict .ui-badge'); return b ? [b.textContent.trim(), b.dataset.status, b.title] : null; })()"
        seen = {}
        for run in ("fail1", "low1", "pass1", "old1"):
            q = open_page(b, run)
            seen[run] = q.evaluate(BADGE)
            q.context.close()
        check("must fail: the run's badge says FAIL, NO VERDICT or PASS, in the evaluator's colours, with the navigator's word in its tooltip",
              [seen[r][:2] for r in ("fail1", "low1", "pass1")] == [["✕FAIL", "error"], ["▲NO VERDICT", "warn"], ["✓PASS", "ok"]]
              and "timeout" in seen["fail1"][2] and "ended" in seen["pass1"][2], seen)
        check("a run recorded before the verdict's fields keeps the navigator's word", seen["old1"][0].endswith("timeout"), seen["old1"])
        for run in ("stopped1", "stopped2", "refused0"):
            q = open_page(b, run)
            seen[run] = q.evaluate(BADGE)
            seen[run + "-status"] = q.evaluate("document.querySelector('#st-live').textContent")
            q.context.close()
        check("must fail: a goal refused after it moved says how long it went, not `refused` (N7b: the contract's word stays, the page's is wording only)",
              seen["stopped1"][0].endswith("stopped after 2.4 s: no room to turn") and "no path" not in seen["stopped1"][0]
              and "refused" in seen["stopped1"][2], seen["stopped1"])
        check("must fail: the N is the navigator's time_s the refusal recorded (the number Mission Control says), not the event's time on the run's clock",
              seen["stopped1-status"].endswith("stopped after 2.4 s: no room to turn"), seen["stopped1-status"])
        check("a run recorded before time_s has the refusal's time from the run's start", seen["stopped2"][0].endswith("stopped after 2 s: no room to turn"), seen["stopped2"])
        check("a goal refused before it moved is `refused`", seen["refused0"][0].endswith("refused") and seen["refused0-status"].endswith("refused"), seen["refused0"])
        page.evaluate("window.miniview.scenes()")
        page.wait_for_function("document.querySelectorAll('#scenespage tr[data-run]').length >= 10", timeout=20000)
        listed = dict(page.evaluate("[...document.querySelectorAll('#scenespage tr[data-run]')].map((r) => [r.dataset.run.split('/').pop(), "
                                    "r.querySelector('.ui-badge .ui-word').textContent])"))
        check("must fail: the scenes page lists each run with the evaluator's verdict where it has one",
              (listed["fail1"], listed["low1"], listed["pass1"], listed["old1"]) == ("FAIL", "NO VERDICT", "PASS", "timeout"), listed)
        check("must fail: the run list says `stopped: refused` where the goal moved, with no N of its own (it has no events, so not the run page's); `refused` where it did not move",
              (listed["stopped1"], listed["stopped2"], listed["refused0"]) == ("stopped: refused", "stopped: refused", "refused"), listed)
        live_outcome = page.evaluate("""(recs) => import('/web/shell/runstore.js').then((m) => {
            const s = new m.RunStore({ json: () => null, onRecord: () => {} });
            s.run = { status: 'live', verdict: 'live', outcome: null, events: [], streams: [], t0: 0, t1: 0 }; s.fr = s._frames();
            recs.forEach((d) => s._apply('event', d)); return s.run.outcome; })""",
            [dict(d, t=t) for t, kind, d in mcapio.read(keys.run_dir(data, "duck/empty-floor/fail1")) if kind == "event"])
        check("must fail: a live run gains its outcome when the evaluated event arrives, as the summary has it",
              live_outcome == get(base, "/api/v1/runs/duck/empty-floor/fail1")[1].get("outcome") == "fail", live_outcome)

        b.close()
    httpd.shutdown()

check.done()
