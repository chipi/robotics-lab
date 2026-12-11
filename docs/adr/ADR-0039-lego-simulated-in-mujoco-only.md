# ADR-0039 — The lab simulates the LEGO robots in MuJoCo only; the kinematic engine and RFC-0037's engine comparison are dropped

**Status:** Accepted by the operator on 2026-12-10. A design record, not an architecture ADR.
**Date:** 2026-12-10
**Context documents:** [RFC-0037](../rfc/RFC-0037-lego-in-mujoco.md) (the LEGO robots in MuJoCo,
beside our 2D simulator, and the two compared),
[ADR-0027](ADR-0027-simulator-first.md) (simulator first),
[ADR-0034](ADR-0034-one-version-of-each-file-format.md) (old files are never rewritten),
[the engine comparison](../wip/lego-v1/COMPARISON.md), [the plan](../wip/DROP-KINEMATIC.md)

## Context

RFC-0037 gave the NXT a second simulator beside the 2D "kinematic" one in `apps/nxt-web`
(`nxt_lab/world.py`): MuJoCo, chosen with `nxt-web --sim --engine mujoco`, and a host kind
`nxt-mujoco-sim` beside `nxt-kinematic-sim`. The RFC's brief, in the operator's words, ended: "Then
later we can also compare our own 2D sim with MuJoCo by running same courses." The comparison was
made on 2026-12-08 (`docs/wip/lego-v1/compare_engines.py`, `COMPARISON.md`).

Since then:

- MuJoCo runs in CI on every push: the `unit` and `pages` jobs of `ci.yml` build the meshes
  (`make ldraw-fetch robots-lego`, cached on the LDraw hash).
- The EV3 has only MuJoCo (`ev3-mujoco-sim`).
- The kinematic world's numbers are guesses its own docstring admits (turn rate 1.5 rad/s, turn slip
  0.9, a 0.4 m track width: "none is a measurement"). The MuJoCo NXT does not share them: it turns by
  its geometry and the contact, and its track width is measured from the model (0.1599 m).
- Two engines doubled the simulated NXT's test legs (the navigator, the prior-map and scene tests each
  ran both) for a result no one acts on: the only judge of which engine is right is the brick (D1).

## Decision

1. The lab simulates the LEGO robots (NXT, EV3) in MuJoCo only. The kinematic engine is deleted:
   `World`, its ray cast and step in `nxt_lab/world.py`, `nxt-web --engine`, the host kind
   `nxt-kinematic-sim`, and every test leg that ran on it.
2. What the two engines shared stays: `WorldParams`, `Box` and `load_scene` in `nxt_lab/world.py`, and
   the check that a start pose is free. `--sim-params` refuses `turn_rad_s`, `turn_slip` and
   `track_geometry`, by name, as removed with the kinematic engine: MuJoCo's geometry decides them.
3. `nxt-mujoco-sim` is the NXT's one host kind. Mission Control has one NXT sim robot folder,
   `robots.nxt-registered` (id `nxt-1`), which names no turn rate. Amended 2026-12-11: the simulator
   and a real brick read the same profile value, 1.85 rad/s (the MuJoCo model's full turn); the split
   of 2026-12-10 (1.5 for a brick, 1.85 for the simulator) was a bug and is removed.
4. RFC-0037's aim "compare our own 2D sim with MuJoCo by running the same courses" is dropped, not
   deferred. `COMPARISON.md` and `compare_engines.py` stay in `docs/wip/lego-v1` as the one comparison
   that was made; the script no longer runs.
5. Runs recorded on the kinematic engine keep `simulator: {"engine": "kinematic"}`. They are not
   rewritten (ADR-0034); readers show the value and never branch on it.
6. `scripts/check_boundaries.py` fails the build when a live file names the removed engine again.

## Consequences

**Positive.** One simulator per LEGO robot; the NXT's guesses stop being numbers anyone reads. Tests
exercise the physics the EV3 and the real brick share. Fewer test legs: the dual-engine tests run once.

**Negative.** Every NXT simulation needs the built meshes and nxt-web's `mujoco` extra
(`make ldraw-fetch robots-lego nxt-sync`); a checkout without them cannot run `--sim` at all. The
pure-Python 2D world's speed (a SimRobot test with no wait) is gone. A MuJoCo run is real time.

**Neutral.** The Pi on a real robot never installed MuJoCo and does not now. Hardware tests do not
start `--sim`.

## Alternatives considered

- **Keep the kinematic engine as a fast fallback.** Rejected: nothing needs it that MuJoCo does not
  serve in CI already, and a second engine keeps the question of which one a test ran on alive.
- **Keep `--engine kinematic` and make MuJoCo the default only.** Rejected: that is the state this
  decision ends, and a deleted flag cannot come back by drift.
- **Record the dropped comparison in a decision log.** The repo has no `docs/history/0002-decisions.md`
  and no D-NNNN entry; the operator chose an ADR.
