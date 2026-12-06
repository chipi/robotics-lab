# Draft for Pollen: duck-sim odometry reads 10 to 15 % long, because of the joints' play

**Status:** draft for the operator to read (first written 2026-11-14, rewritten 2026-12-06 from
[RFC-0035](../rfc/RFC-0035-odometry-play.md)). **Not sent.** It goes to `pollen-robotics/microduck`
only on the operator's explicit approval, together with the rest of what we have to tell Pollen.
Whether as an issue, a pull request with the patch, or a message is the operator's choice too.

---

**Title:** duck-sim: robotd's contact odometry reads 10–15 % long on the backlash scene, because the
joints' play is not in its kinematics (measured); `mapping-design.md` says ~0.3 %/m

On `main` (094d4bb4), `scripts/duck-sim` on its default `backlash` scene with the pinned set v10,
robotd's odometry (`robot.state.odom.position`) reports more distance than the simulated trunk
travels, and more the slower the duck walks: truth / odometry 0.845 to 0.853 at 0.2 m/s, 0.902 to
0.918 at 0.3 m/s, 0.930 at 0.4 m/s, straight walks. `docs/design/mapping-design.md` §1 says the twin
drifts about 0.3 % per metre. mapd builds its pose and its map from this odometry, so both come out
in the odometry's metres while the depth frames are in true metres.

**What causes it, measured.** The contact odometry works the trunk out from the servos' angles
(`Odometry::update`, the FK of `robot_walk.xml`). On the backlash scene each servo is followed by a
passive hinge with ±1° of play, so the leg's links are not where the servos are. We replayed robotd's
own `odometry` crate offline on logged walks, once on the servos' angles and once on the links'
(servo + play, read from MuJoCo):

| vx (m/s) | robotd live | replay, servo angles | replay, servo + play |
| --- | --- | --- | --- |
| 0.2 | 0.845, 0.853 | 0.845, 0.853 | 0.985, 0.986 |
| 0.3 | 0.906, 0.902 | 0.906, 0.902 | 1.003, 1.000 |

(truth / odometry, per 8 s walk; truth is the trunk's travel in MuJoCo.) The servo replay equals
robotd's live odometry, so the replay is robotd's code; with the play the error drops to 1.5 % or
less, which bounds foot slip and everything else. The play over-reads because it switches sides
within each step: when a joint's load reverses, the link moves through its play while the servo
does not, and the FK counts that as stride.

**What we tried in robotd's place.** A model of the play (each link taken at its limit on the side
it sits) reads within 1 % when the side is known. We found no signal robotd has that says the side:
the servo's position error and its signed force agree with it in 54 % of samples, the leg's
stance/swing phase in 68 to 70 %, and none of them moved the replay closer than 1 %. A fixed offset
per joint changes nothing. On a real servo the current's sign may carry the side; in the simulator's
servo model it does not.

**What we do now, on our side.** A per-robot table in robotd's settings, `[odometry]
scale_by_speed`, scales each odometry step by the table's value at the forward speed commanded
while it was walked, before the state is published, so mapd builds in true metres. With it, on the
same straight walks: truth / robotd and truth / mapd 0.996 to 1.010. The table is a fitted number
per robot, not a model of the cause; a real duck would need its own. The patch is about 130 lines
(the `odometry` crate, `robotd-params`, `robotd`'s main loop, and a hook in `duck-sim` that appends
a settings file); we can share it if it is useful.

**Not checked.** A real duck (its play is not measured; ±1° is the scene's figure). Turns (the walks
are straight). Whether the 0.3 %/m in `mapping-design.md` was measured on another set or scene.

**Possibly useful.** `simulation.md` §11 or `mapping-design.md` §1 could say which set and scene the
0.3 %/m was measured on.

**Setup.** x86_64 Linux workstation; microduck `094d4bb4`, microduck_rl `develop` `0daab160`, set
v10 from `scripts/duck-sim`'s seeding; `DUCK_SIM_VIEWER=0`, real time at 1.00×. The probe that reads
the links' angles is a small addition to the body server (a `probe` op); the scripts and the replay
are in chipi/robotics-lab (links to add).

Investigated with an AI coding agent. I checked the numbers above by rerunning them.

---

**Notes for the operator (not part of the draft):**

- What to send it with: the operator's list of feedback for Pollen. This draft is one item of it.
- The links to our scripts are placeholders (`robots/duck/sim/probes/odom_play_slip.py`,
  `odom_play_slip_report.py`, `odom_replay/`; the body server's probe in
  `robots/duck/sim/patches/body-server-touches.patch`; the robotd patch in
  `robots/duck/sim/patches/robotd-odometry-scale.patch`). The repository is public
  (`gh repo view chipi/robotics-lab`: PUBLIC, 2026-12-06), so Pollen can open them.
- The 0.4 m/s figure (0.930) is from 2026-11-14's probe (`odom_vs_truth.py`), not the 2026-12-04
  walks.
- "We can share it" offers the patch; strike it if you would rather not.
- The "x86_64 Linux workstation" line names no hardware beyond that; add what you are comfortable
  sharing.
