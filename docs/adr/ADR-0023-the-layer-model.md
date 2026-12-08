# ADR-0023 — The layer model: a robot fills the platform's layers with its own plugins

**Status:** Accepted by the operator: the profile and plugins on 2026-11-19
([RFC-0020](../rfc/RFC-0020-robot-profiles-and-plugins.md)), the navigator for any robot and the
local-control layer on 2026-11-23 and 2026-11-26, the layers on 2026-11-30
([RFC-0025 §3.12](../rfc/RFC-0025-mvp1-to-mvp2.md), revision L1). The advisor's second review of
revision L1 is pending.
**Amended 2026-12-08:** decision 5 is extended by
[ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md) ([RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md)
D8 to D12): the robot-neutral plugins are named for the capability and live in the core, the map is
the core's, and a capability follows its sensor. Decisions 1 to 4 and 6 to 8 are unchanged.
**Date:** 2026-11-30
**Scope:** architecture: the platform's core shape; every robot, every navigator.

## Context

The goal (the operator, 2026-11-19) is "a robot platform where we can load any robot", and "not to
apply in practice things that we really learned on one robot only; instead each robot brings its
impact on planning, like little plugins". The navigator was written for the duck: mapd, the 8x8
depth sensor, the head and `robotd` were assumed outright. The next robots are a wheeled TurtleBot3
Burger running ROS 2 and a tracked NXT. A learned local controller now exists for the duck, and
the operator wants it compared with the rules on the same robot, everything else the same.

## Decision

1. **A robot brings a profile (data) and plugins (code).** The shared parts (planning, exploring,
   the safety rules, goals, the views) hold no robot's numbers; a lesson learned on one robot is a
   number in its profile or code in its plugin.
2. **Six layers, the same for every robot:** sensing (feeds the others), localisation and mapping,
   planning and behaviour, local control, safety (cross-cutting), locomotion.
3. **Three words, one meaning each.** A *layer* is one of the six. A *plugin* fills a layer for one
   robot, named and versioned (`tof8x8@1`, `mapd@1`, `rules@1`, `learned@<sha8>`). A *provider*
   supplies a plugin: `ours` (code in this repository) or `robot` (the robot's own stack, through
   its connector). The profile's block is `layers`; "slot" and "module" are not used.
4. **Planning and behaviour has no per-robot plugin of ours.** Goals, exploration and recovery are
   one layer; its provider is the navigator's core or the robot's own stack. Recognising objects is
   a capability, not a layer.
5. **One navigator for every robot:** a core that knows no robot, and each robot's plugins behind
   interfaces written without one robot's shape.
6. **A system is a robot and its layers' plugins**, named in the run's build identity. Two systems
   that differ in one layer are the comparison the platform is built for (the duck with `rules@1`
   against the duck with a learned local controller). Every tick says which layer decided, derived
   from the records a run already has.
7. **Both robot joins are this shape** with different providers
   ([ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md)): the interface join is `ours` above
   locomotion except where the profile says `robot`; the contract join is `robot` for localisation,
   planning, local control and the stack's own safety.
8. **No interim state.** The rename from `plugins` to `layers` is done everywhere in one step, and
   every stored profile is migrated, not read in two shapes. *Note (2026-12-03): this holds for
   every change of a file format's shape, not only this rename
   ([ADR-0034](ADR-0034-one-version-of-each-file-format.md)).*

## Consequences

- A second robot is a profile and plugins, not a fork of the navigator; the duck's behaviour must
  stay unchanged through the split (its verdicts are the proof).
- The Burger's mapper (SLAM Toolbox) is a plugin with provider `robot`, declared in its profile.
- Mission Control shows each robot's layers, providers, versions and health; the Observatory shows
  per run which layer had the last word.
- Learned plugins are bound to their robot and layer
  ([ADR-0028](ADR-0028-the-learning-lifecycle.md)).
- The safety layer is declared per entry ([ADR-0024](ADR-0024-who-can-stop-or-act.md)).

## Alternatives considered

- **A duck navigator per robot, or ROS 2 as the foundation:** rejected in
  [ADR-0020](ADR-0020-robots-behind-our-own-interfaces.md).
- **"Slot" or "module" for the plugin's place:** rejected; "module" already means a code module.
- **Goals, exploration and recovery as separate layers; recognising objects as a layer:** rejected
  (the operator, 2026-11-30, answers 1 and 2).
- **Reading profiles in two shapes during a migration:** rejected; no early debt.

## Built

Partly. The profile, five plugin interfaces including `local_controller`, `rules@1` and
`learned@<sha8>`, and `ctrl@`/`walker@` in the build identity exist. Not built: the `layers`
block, the robot-free navigator core, the decider, the layers in `hello` (RFC-0025 steps 2, 3, 5b,
7, 8). *Update 2026-12-08: the robot-free core now exists in part as `libs/navcore`
([RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md), steps 0 to 5 and 6 part a built); its
shape for every robot is [ADR-0035](ADR-0035-a-robot-is-a-type-of-robot.md).*

## Inventory

RFC-0020-1, -2, -3, -4, -5; RFC-0022-5; RFC-0025-9, -10, -14, -15, -23, -24, -35, -36, -38, -39,
-41, -42; RFC-0005-3; RFC-0032-5 ([the inventory](INVENTORY.md)).
