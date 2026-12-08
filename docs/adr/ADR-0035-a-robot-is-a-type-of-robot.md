# ADR-0035 — A robot is a type of robot: one navigator, plugins by capability, the map is the core's

**Status:** Accepted by the operator on 2026-12-08, as RFC-0038's revision 3 (D8 to D11) and its
decision on sites (D12, "Yes, extend sites"). The operator: "I don't need LEGO robot specific
things. I need LEGO robot is just a type of a robot. Navigation should work the same for any kind of
robot, and all the capabilities should be the same for everyone, just based on what kind of sensors
robot have. Localization should be different, but the way how we load the map, do the planning and
other stuff should be the same for all of them."
**Date:** 2026-12-08
**Scope:** architecture: the navigator's shape for every robot; where a robot's plugins live; where
the map comes from; what a location is.
**Context documents:** [RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md) (sections 6 and 9),
[ADR-0023](ADR-0023-the-layer-model.md) (the layers; decision 5 is "one navigator for every
robot"), [ADR-0031](ADR-0031-generalise-at-three-cases.md) (three cases),
[RFC-0016](../rfc/RFC-0016-objects-and-semantic-map.md) (sites and areas)

## Context

RFC-0038 split the duck's navigator into a core, `libs/navcore`, and plugins. Its first revision
(D1 to D7) still treated the LEGO robots as a special case: their plugins went in their own package
(`robots/lego`), their localisation, `dead_reckoning@1`, built its own bounded grid, and mapd for
them was left to the Pi module's work. That would have made a second navigator in everything but
name: one path for the duck's mapd grid, another for a robot with only odometry.

The operator also asked for planning ahead: a robot in a new apartment plans on a map it is given,
before it has been there. Not everything is SLAM.

## Decision

1. **One navigator for every robot.** The code path is the same for the duck, the NXT, the EV3 and
   the Burger. What differs is the robot's profile, its plugins and its localisation. The core has
   no LEGO-specific and no duck-specific code. (Extends [ADR-0023](ADR-0023-the-layer-model.md)
   decision 5.)
2. **Plugins are named for the capability, and the robot-neutral ones live in the core.**
   `diffdrive@1` is any differential drive, `range1d@1` any single-beam range sensor,
   `dead_reckoning@1` any odometry. They live in `navcore.plugins` (the operator chose this over a
   separate library). A robot's folder holds its profile, its registration and only the plugins that
   exist for that one robot: the duck's gait, head, mapd binding and learned controller. (D8.)
3. **The map is the core's; localisation places the robot on it.** The core gets its grid from a
   map source and plans, keeps out and guards on it the same way for every robot. The sources, all
   three chosen by the operator:
   - a prior map from a file (a floor plan, the iPhone's LiDAR scan, an exported occupancy grid);
   - a site's saved map (decision 5);
   - a live map from a SLAM-capable localisation (mapd; SLAM Toolbox for the Burger).

   For simulator runs the scene is a fourth source, a deliberate known-map mode, separate from the
   exploring runs, which never see the scene ([ADR-0022](ADR-0022-the-truth-rule.md)). A
   localisation plugin gives a pose and, if it can, a live map; it does not build the grid for a
   robot that cannot. (D9.)
4. **Capabilities follow sensors.** A capability is present when a sensor feeds it and inert when
   none does: a cliff guard over a range plugin that reports no drops never fires. The navigator
   reads only the profile blocks a robot has; there is no robot-kind branch. (D10.)
5. **A location is a site.** The library of locations is RFC-0016's site, extended with its maps
   (prior grids, scans, scenes) and a library view; one concept, no second store. A run is in a
   location chosen from the library: one seen before, one revisited, or a new one to explore. The
   operator, asked whether to extend sites or add a store: "Yes, extend sites". The design (formats,
   import, how a location is chosen and kept) is its own RFC, RFC-0040, accepted 2026-12-08.
   (D11 and D12.)

## Consequences

Positive:

- A new robot is a profile, a registration, the plugins only it needs and a localisation. The NXT,
  the EV3 and the Burger share one set of capability plugins.
- A robot with no SLAM can plan: on a given map before it has been there.
- The map source is the one place map formats and conversions live.

Negative:

- `navcore` grows a `plugins` package and must stay free of robot imports (the boundary table checks
  it).
- Step 9 of RFC-0038 built the LEGO plugins in `robots/lego`, and `dead_reckoning@1` with a grid;
  steps 7a and 6e move and strip them: work done twice.
- The duck's behaviour must stay unchanged through steps 6d, 6e and 7a; its proof is the
  characterisation tests and the milestone batches against the baseline (RFC-0038 section 4).
- A known-map mode in the simulator is a way to leak the scene into a run. It is a mode, named in
  the run, and an exploring run does not take it.

Neutral:

- Profile v2 and the `layers` rename (RFC-0025 step 2) stay a separate step; plugins by capability
  fill the layers of [ADR-0023](ADR-0023-the-layer-model.md) as before.
- Which sensor maps first on the LEGO and Pi robots is RFC-0039's: the RPLIDAR C1 with SLAM Toolbox,
  then the 8x8 with mapd (the operator, 2026-12-08).
- Who records a LEGO goal run is RFC-0038 D13, not this record: the navigator.

## Alternatives considered

- **LEGO plugins in `robots/lego`, a grid in `dead_reckoning@1`** (RFC-0038 D2, D5 and step 9 as
  first accepted): rejected by the operator on 2026-12-08; it keeps one set of plugins per robot kind.
- **A separate library for the capability plugins:** rejected; the operator chose `navcore.plugins`.
- **Each localisation plugin builds its own grid:** rejected with D2; a robot with odometry only
  could not plan on a map it was given.
- **A second store for locations beside the sites:** rejected ("Yes, extend sites").
- **Wait for MVP 2 for the split:** rejected earlier (RFC-0038 D1, the operator: "separate nav from
  duck as a way to establish better seams in v1").

## Built

Partly (2026-12-08). `libs/navcore` holds the robot-neutral modules; the LEGO connector
(`libs/legoconnect`) and the NXT's and EV3's plugins exist in `robots/lego` and pass conformance on
stubs; sites and areas exist in Mission Control. Not built: `navcore.plugins` (RFC-0038 step 7a), the
map source (6e), the navigator reading only the blocks a robot has (6d), a site's maps and the
library view (RFC-0040).

**The duck's shape still in the core (the advisor's review, 2026-12-08, m4 and B1).** Decision 1
says no duck-specific code in the core; `libs/navcore` does not meet it yet. Left in it:
`RobotKit.tof_cal` (`interfaces.py:282`) and the calibration row's `tof` key; reads of
`sensors.tof8x8` (`navigator.py:233`, `:282-312`); mapd in the core's events and its unconditional
`map` socket (`navigator.py:216-217`); the duck's profile blocks (`localisation.fix`,
`error_budget`, `looking.*`) read by the core, which the NXT's and EV3's profiles do not carry.
Step 6d removes it (RFC-0038 section 10, D14 and D21); until it is built, decision 1 is a target.

**Notes, 2026-12-08.** [RFC-0040](../rfc/RFC-0040-locations-and-prior-maps.md), the design that
decision 5 left to a separate RFC, is accepted (the operator, the same day); nothing in it is
built. The advisor's second review is in ([the review](../wip/ADVISOR-REVIEW-2026-12-08.md);
RFC-0038 section 10, D14 to D21): it changes the step order, not this ADR's decisions.

## Inventory

RFC-0038-8, -9, -10, -11, -12 (amending -2 and -5); RFC-0016-5 ([the inventory](INVENTORY.md)).
