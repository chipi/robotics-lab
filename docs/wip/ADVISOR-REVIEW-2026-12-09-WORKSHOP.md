# The advisor's review of PRD-007, RFC-0042, RFC-0043 and the onboarding note, 2026-12-09

**Reviewed:** [PRD-007](../prd/PRD-007-workshop.md), [RFC-0042](../rfc/RFC-0042-the-workshop.md),
[RFC-0043](../rfc/RFC-0043-sensor-profiles-and-units.md) and
[Onboarding a sensor](SENSOR-ONBOARDING.md), at commit dc58c77, read-only, against the code on
main. The operator (2026-12-09) accepted all fifteen findings, including the advisor's
recommendation for run identity, which replaces the run-identity text RFC-0043 section 3.4 had.

## The findings, and where each was applied

| # | Finding | Applied in |
| --- | --- | --- |
| 1 | Run identity: resolve at accept time, not run time; the navigator reads one profile file, so no runtime chain; the profile checksum stays the one identity; provenance (page id, revision, blob id; unit label, serial, revision, firmware, record hash) recorded beside it; a fact-to-field table | RFC-0043 3.4, 3.6, 3.7, 4, Q2 |
| 2 | Motion benches are real work: the LEGO navigator has no calibration procedure and a calibration leaves no run; the gyro's sign is a stage-2 check | RFC-0042 section 4 (W2c) and 3.6; PRD-007 success criteria; onboarding gap 4 |
| 3 | Units: per machine, in a Workshop-owned file the installation file points to; `history`; no `unit` in the robot profile; ISO dates; the installation's real keys | RFC-0043 2, 3.1, 3.2, 3.3; RFC-0042 3.2, Q2, Q3; PRD-007 FR3, Q2, Q3; onboarding gap 10 |
| 4 | Leases: every live session on a robot takes the lease and never calls drive; a desk unit takes none | RFC-0042 3.3, Q5; PRD-007 FR5; the plan's seams |
| 5 | Raw frames: nothing deleted after 30 days; N decided at record time by role | RFC-0042 3.5; onboarding gap 6 |
| 6 | A session as a run: the stand is the run's robot, key `workshop/<bench>/<run>`, new fields additive; one run store | RFC-0042 3.2, 3.3, 3.5, Q4, section 8 |
| 7 | Stage state computable from recorded input identities, `conformance.json` and a local proposal file; the furthest stage is a max over (simulator, unit) with a count | RFC-0042 3.4; onboarding stages 2 and 7 |
| 8 | ADR-0038 supersedes ADR-0025 (already done); "a reflex distance" struck from the navigator settings | ADR-0038; RFC-0042 3.7, RFC-0043 3.2 |
| 9 | RFC-0039 overlap: its camera model and characterisation are Workshop stages 4 and 5; a pre-W1b wall recording should import as a `baseline` | RFC-0039 revision note; RFC-0042 3.5 |
| 10 | No "no MuJoCo gyro" claim remains (the gyro exists in `apps/ev3-gate/ev3_sim_mujoco.py`) | checked in the six files; none found |
| 11 | A `lab-bench` command in `libs/runner` runs simulator sessions; the app never hosts MuJoCo | RFC-0042 3.5 and W1b |
| 12 | LEGO live rates: 2 Hz (at most 10) through Mission Control, 20 Hz polled by the connector; the `rate` test measures the path; W2a uses the connector path | RFC-0042 2, 3.5, W2a, section 8; PRD-007 FR5; onboarding gap 11 |
| 13 | Proposals are files in the app's state folder; the pull request is opened by an agent or the operator; the app has no git write or push rights | RFC-0042 3.1, 3.2, 3.7; PRD-007 FR7 |
| 14 | PRD success criteria: the sixteen ids as W0a's first artifact; the camera criterion split; the stage-6 pass rule as bench data (provisional); the iPhone needs a tape bench; a truth unit is at stage 6 or external; dependencies named | PRD-007 success criteria; RFC-0042 Q6, 3.5 |
| 15 | `navigator-api-1.11.json`; the A/B override is new for `lab-challenge` only; seam rows 19 and 20 land with W0a, 21 with W0b | RFC-0043 3.6; RFC-0042 3.3 |

## The operator's decisions, 2026-12-09

- All fifteen findings accepted.
- ADR-0038 supersedes ADR-0025 (apps are added by the state they own).
- Run identity is resolved at accept time: one checksum, provenance recorded.
- Units per machine in a Workshop-owned file; a unit calibration is applied as a profile version
  by Mission Control; the Workshop proposes.
- The stage-6 pass rule is data in the bench file and provisional.

## What the review did not check

- The mockup.
- External facts (the makers' numbers, the datasheets, the standards).
- Whether the duck's navigator writes a run for a calibration.
- nxt-web's `us_rays` default.
- Whether Mission Control reloads the installation file per request.
- The LEGO connector's second socket.
- Whether `libs/web` serves a third app.
- Gazebo.
- No tests were run.
