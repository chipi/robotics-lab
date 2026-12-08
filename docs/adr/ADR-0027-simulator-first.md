# ADR-0027 — Simulator first: a simulator is a host kind, the platform keeps wall time, real runs rehearse first

**Status:** Accepted by the operator: the host and the payload split on 2026-11-19 and the
host kinds on 2026-11-20 ([RFC-0021](../rfc/RFC-0021-sim-host-and-payload.md), §3.1),
simulator-first real runs on 2026-11-24
([RFC-0014 §3.4.2](../rfc/RFC-0014-mission-control.md)), the clock rule and the host kind beside
the connector on 2026-11-23 ([RFC-0025 §3.4, §3.6](../rfc/RFC-0025-mvp1-to-mvp2.md)). Written as
an ADR on 2026-11-30.
**Date:** 2026-11-30
**Scope:** architecture: how anything is tested before it reaches a real robot.

## Context

The lab is simulator-first: no real duck exists yet, and the Burger arrives in Gazebo before it
arrives on the floor. The operator, 2026-11-20: "different robots bring different simulators ... we
want our explorer and control to work with all of those combinations". Simulators keep their own
clocks, reset differently, and can run slower than real time.

## Decision

1. **A simulator is a host kind.** Everything that knows a simulator (reset, the robot's
   connections, a truth reader, a scene writer) lives behind its kind; nothing outside it names
   Pollen, MuJoCo, Gazebo or ROS. The runner, the evaluator, the recording, the Observatory and Mission
   Control are the same for every kind.
2. **The host kind is separate from the robot's connector.** A robot is one id with variants `sim`
   and `real`; the connector does not know it is in a simulator.
3. **Any navigator implements one small payload contract** (hello, localise, start, status,
   cancel, stop), the same contract as Mission Control's navigator API.
4. **The platform keeps wall time.** Simulator time is recorded beside it; the connector is where
   the two clocks meet. A run whose real-time factor falls below the threshold is the anomaly
   `rtf_low` and gets no verdict.
5. **A goal on a real robot runs only after a passing simulator run of the same goal**; a goal can
   opt out only explicitly, and the MCP server refuses real runs unless started for them.

## Consequences

- A second simulator is a module, not a fork: `pollen-duck-sim` and `nxt-kinematic-sim` exist, and
  `gazebo-turtlebot3` is planned. *Update 2026-12-08:* the kinds in `libs/simhost/src/simhost/kinds.py`
  are `pollen-duck-sim`, `nxt-kinematic-sim`, `nxt-mujoco-sim` and `ev3-mujoco-sim`. A kind may carry
  more than one engine: the NXT's 2D world and its MuJoCo model sit behind the same world interface,
  the engine is named in the kind and recorded in the run, and nothing decides which is right but
  the brick ([RFC-0037](../rfc/RFC-0037-lego-in-mujoco.md), Accepted 2026-12-08). The host kind
  contract of decision 1 is built ([RFC-0028](../rfc/RFC-0028-host-kind-contract.md), Accepted
  2026-12-02, steps 1 to 6 merged), with a boundary check that nothing outside `simhost` reads a
  kind's fields.
- A reset is an ordered sequence the connector must prove; the clock epoch becomes first-class in
  the run (RFC-0025 §3.6, step 5a).
- A learned controller stays simulator-only until a safety review lifts it
  ([ADR-0028](ADR-0028-the-learning-lifecycle.md)).

## Alternatives considered

- **Simulator time only, or a platform clock with pause and step:** the first rejected (a reset
  sends time back, which the run writer refuses), the second left open, not built (RFC-0025 §8.4).
- **One navigator contract per robot:** rejected for one small contract any navigator implements.

## Built

Yes for host kinds, the payload contract, `rtf_low` and `sim_first`. Not built: the Gazebo kind,
the clock epoch, the proven reset sequence.

## Inventory

RFC-0021-3, -4, -5; RFC-0025-17, -18, -19, -20, -21, -30; RFC-0014-13; RFC-0030-7; RFC-0028-1, -2,
-4, -7, -9, -10; RFC-0033-8 ([the inventory](INVENTORY.md)).
