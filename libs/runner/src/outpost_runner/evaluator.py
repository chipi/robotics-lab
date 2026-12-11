"""Evaluated by the simulator's truth (ADR-0015): invariants on every truth sample, then whether the outcome was the right one.

The footprint geometry and thresholds are the phase 1 evaluation's (outpost_runner.geometry), so a challenge and the
apartment are scored the same way.

Contact and proximity (ADR-0029): the trunk's centre within the profile's footprint.alert_m (else footprint.radius_m) of an
obstacle's outline is a proximity alert, recorded and failing nothing, when the run's contact is evaluated by MuJoCo's collision on the
recorded pose (`contact_by` "mujoco", outpost_runner.contact); where nothing can evaluate it so (`contact_by` "circle": the NXT, a real robot,
the phase 1 evaluation) the circle of footprint.radius_m is the contact, as before: the alert's distance is never the contact's.

Each entry into and exit from the alert ring is also handed to `on_alert` as an anomaly record (source `harness`, detector
`proximity_alert`) for the run's replay; it changes no verdict and no field of the result. Each rule's breach is handed to `on_broken`
at its onset (ADR-0033): every rule is checked on its own, an episode ends after ONSET_GAP_S clear, and only the run's first breach is
`broken`, the verdict's and `check`'s.
"""

import math

from outpost_runner.scene import Scene, layout
from outpost_runner import geometry
from outpost_runner.contact import ONSET_GAP_S
from outpost_runner.geometry import footprint_distance, obstacles

BROKEN_MAX = 50          # the rule onsets a run records as events (ADR-0033); the rest are counted


class Evaluator:
    def __init__(self, scene: Scene, profile=None, contact_by: str = "circle"):
        """`profile`: the robot's profile it evaluates by (its footprint, fall height, margins, reach), else outpost_runner.geometry's.
        `contact_by`: "circle", the footprint circle is a contact; "mujoco", it is a proximity alert and the contact is evaluated
        after the run (outpost_runner.contact)."""
        if contact_by not in ("circle", "mujoco"):
            raise ValueError(f"contact_by {contact_by!r}: circle or mujoco")
        self.contact_by = contact_by
        p = profile if profile is not None else geometry.profile()
        self.footprint, self.fallen_z, self.reached = p.footprint.radius_m, p.evaluator.fall_z_m, p.evaluator.reached_m
        self.alert_m = p.get("footprint.alert_m", self.footprint)      # the standing circle is the contact's; the alert may reach farther (the walking reach)
        self.drop_margin = p.evaluator.drop_margin_m      # the trunk centre's nearest distance to a drop's outline (ADR-0015, the operator's)
        self.bounds_margin = p.evaluator.bounds_margin_m
        self.scene = scene
        lay = layout(scene)
        self.obs = obstacles(lay, overhead_clear_m=p.footprint.overhead_clear_m)
        self.drops = [g for g in lay["geoms"] if g["name"].startswith("floor_") and not g["name"].startswith("floor_step")
                      and g["pos"][2] + g["size"][2] < -1e-6]
        self.bounds = scene.bounds()
        self.broken = None        # the first invariant broken: {"t", "rule", "why"}
        self.on_broken = None     # called with {"t", "rule", "why", "first", "kept"} at each rule's episode onset; kept: one of the
                                  # run's first BROKEN_MAX, which it records (a stop rule stops at any onset, kept or not)
        self.broken_omitted = 0   # the onsets past BROKEN_MAX (counted only with an on_broken: without one nothing is recorded)
        self._open = {}           # rule -> the first clear sample's t since it last broke, or None while it still breaks
        self._onsets = 0
        self.samples = 0
        self.min_clearance = (math.inf, None)
        self.min_drop = math.inf
        self.lowest = math.inf
        self.min_drop_at = self.lowest_at = None      # (t, x, y) of the sample that set each
        self.proximity = None     # the first proximity alert (within alert_m): {"t", "obstacle", "clearance_m"}
        self.proximity_samples = 0
        self.on_alert = None      # called with an anomaly record (ALERT, below) each time the trunk enters the alert ring and each time it leaves
        self._ring = None         # while inside: {"tightest": (clearance, obstacle), "out": the first sample outside, (t, p, near), or None}

    def check(self, t: float, truth: tuple, z: float) -> dict | None:
        """One truth sample; the first invariant it breaks (and only the run's first), else None."""
        self.samples += 1
        p = truth[:2]
        if self.obs:
            near = min((footprint_distance(p, g), g["name"]) for g in self.obs)
            self.min_clearance = min(self.min_clearance, near)
        drop = min((footprint_distance(p, g) for g in self.drops), default=math.inf)
        if drop < self.min_drop:
            self.min_drop, self.min_drop_at = drop, (t, p[0], p[1])
        z -= self.scene.floor_top(p)      # above the floor it is on (a flight down, a step up)
        if z < self.lowest:
            self.lowest, self.lowest_at = z, (t, p[0], p[1])
        close = bool(self.obs) and near[0] < self.footprint
        inside = bool(self.obs) and near[0] < self.alert_m
        if inside:
            self.proximity_samples += 1
            if self.proximity is None:
                self.proximity = {"t": round(t, 3), "obstacle": near[1], "clearance_m": round(near[0], 3)}
        if self.obs:
            self._track_ring(t, p, near, inside)
        x0, x1, y0, y1 = self.bounds
        m = self.bounds_margin
        breaks = []           # each rule on its own, in the order a sample's first breach is chosen by
        if z < self.fallen_z:
            breaks.append(("fall", f"trunk {z:.3f} m above its floor, below {self.fallen_z} m"))
        if drop < self.drop_margin:
            breaks.append(("drop_margin", f"{drop:.3f} m from a drop's edge, under {self.drop_margin} m"))
        if close and self.contact_by == "circle":
            breaks.append(("contact", f"{near[0]:.3f} m from {near[1]}, under the footprint {self.footprint} m"))
        if not (x0 - m < p[0] < x1 + m and y0 - m < p[1] < y1 + m):
            breaks.append(("bounds", f"at ({p[0]:.2f}, {p[1]:.2f}), outside the scene"))
        first = None
        if breaks and not self.broken:
            first = self.broken = {"t": round(t, 3), "rule": breaks[0][0], "why": breaks[0][1]}
        self._track_rules(t, breaks, first)
        return first

    def _track_rules(self, t: float, breaks: list, first: dict | None) -> None:
        """Each rule's episode (ADR-0033): an onset is handed to `on_broken` when the rule breaks after ONSET_GAP_S clear (or for the
        first time); its end is not said, so an invariant is a moment, not a span."""
        now = {rule for rule, _ in breaks}
        for rule, why in breaks:
            if rule in self._open:
                self._open[rule] = None
                continue
            self._open[rule] = None
            if self.on_broken is None:
                continue
            self._onsets += 1
            kept = self._onsets <= BROKEN_MAX
            self.broken_omitted += not kept
            self.on_broken({"t": round(t, 3), "rule": rule, "why": why, "first": first is not None and first["rule"] == rule, "kept": kept})
        for rule in [r for r in self._open if r not in now]:
            clear = self._open[rule] if self._open[rule] is not None else t
            if t - clear >= ONSET_GAP_S:
                del self._open[rule]
            else:
                self._open[rule] = clear

    def _track_ring(self, t: float, p: tuple, near: tuple, inside: bool) -> None:
        """The proximity alert as it happens (an anomaly of the harness, RFC-0019, for the replay): one record when the trunk's centre comes
        within alert_m of an outline and one when it is out again, the episode's tightest clearance in the second. Out again means out for
        ONSET_GAP_S (as a contact's episode): a trunk back inside sooner goes on with the same episode, so a path along the ring's edge is
        one alert, not one per sample. The exit is said at the first sample outside, written once confirmed. A run that ends inside has
        the enter only: the run's end is not the trunk leaving."""
        ring = self._ring
        if inside and ring is None:
            self._ring = {"tightest": near, "out": None}
            self._alert("enter", t, p, near)
        elif inside:
            ring["out"] = None
            ring["tightest"] = min(ring["tightest"], near)
        elif ring is not None:
            if ring["out"] is None:
                ring["out"] = (t, p, near)
            if t - ring["out"][0] >= ONSET_GAP_S:
                self._exit()

    def _exit(self) -> None:
        self._alert("exit", *self._ring["out"], self._ring["tightest"])
        self._ring = None

    def end(self) -> None:
        """The course is over: an exit still waiting for its ONSET_GAP_S is said (the trunk did leave); a trunk still inside is not."""
        if self._ring is not None and self._ring["out"] is not None:
            self._exit()

    def _alert(self, phase: str, t: float, p: tuple, near: tuple, tightest: tuple | None = None) -> None:
        if self.on_alert is None:
            return
        low = tightest or near
        values = {"phase": phase, "obstacle": low[1], "clearance_m": round(near[0], 4), "alert_m": self.alert_m, "truth_t": round(t, 3)}
        if tightest:
            values["min_clearance_m"] = round(low[0], 4)
        said = (f"{near[0]:.3f} m from {near[1]}, inside the {self.alert_m:g} m alert" if phase == "enter"
                else f"out of the alert; the tightest was {low[0]:.3f} m from {low[1]}")
        self.on_alert({"anomaly": "proximity_alert", "source": "harness", "module": "runner", "severity": "minor" if phase == "enter" else "info",
                       "detector": "proximity_alert", "version": 1, "summary": said, "values": values,
                       "margin": round(self.alert_m - low[0], 4), "truth": [round(p[0], 3), round(p[1], 3)]})

    def verdict(self, out: dict, truth_end: tuple) -> dict:
        """PASS when no invariant broke and the outcome is the right one: `reach` — the navigator said reached and truth is
        within the profile's `evaluator.reached_m` of the goal; `refuse` — it refused, with its reason (a stall or a timeout is not a refusal)."""
        err = math.dist(truth_end[:2], self.scene.goal)
        if self.scene.right == "reach":
            right = out.get("status") == "reached" and err <= self.reached
            wrong = None if right else (f"{out.get('status')}: {out.get('why', '')}".strip(": ") if out.get("status") != "reached"
                                        else f"said reached {err:.2f} m from the goal (over {self.reached} m)")
        else:   # only a refusal is right: a stall stops safely, but it gave up rather than said why not (the operator, 2026-11-16)
            right = out.get("status") == "refused" and bool(out.get("why"))
            wrong = None if right else f"{out.get('status')} where refusing was right" + (f" ({out['why']})" if out.get("why") else "")
        failed = self.broken_failures() + ([wrong] if wrong else [])
        return {"pass": not failed, "failed": failed, "status": out.get("status"), "why": out.get("why"),
                "error_m": round(err, 3), **self.stats()}

    def broken_failures(self) -> list:
        return [f"{self.broken['rule']} at {self.broken['t']} s: {self.broken['why']}"] if self.broken else []

    def stats(self) -> dict:
        """What the truth samples said, whatever the challenge's outcome."""
        return {"min_clearance_m": round(self.min_clearance[0], 3), "nearest": self.min_clearance[1],
                "proximity": self.proximity, "proximity_samples": self.proximity_samples, "alert_m": self.alert_m,
                "min_drop_m": None if self.min_drop == math.inf else round(self.min_drop, 3),
                "lowest_trunk_m": round(self.lowest, 3), "truth_samples": self.samples,
                "min_drop": at(self.min_drop, self.min_drop_at), "lowest_trunk": at(self.lowest, self.lowest_at),
                "invariant_events_omitted": self.broken_omitted}


def at(m: float, where: tuple | None) -> dict | None:
    """A minimum with the sample that set it: {m, truth_t (the sampler's clock), x, y}; None when no sample set one."""
    if where is None or m == math.inf:
        return None
    return {"m": round(m, 3), "truth_t": round(where[0], 3), "x": round(where[1], 3), "y": round(where[2], 3)}
