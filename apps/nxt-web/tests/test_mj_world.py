"""The MuJoCo world (nxt_lab.mj_world, RFC-0037 step 2): the 2D world's interface over the Shooterbot's physics model.
Run: make test-unit, or apps/nxt-web/.venv/bin/python apps/nxt-web/tests/test_mj_world.py from the repo.

Needs the meshes `make robots-lego` builds (not committed): without them it prints SKIP and says why. Every number below is the model's
(assumed masses, friction, motor), not the brick's. The 2D world's numbers are given beside it where they compare."""

import math
import sys
import time
from pathlib import Path

import numpy as np

failures = []
REPO = Path(__file__).resolve().parents[3]
APARTMENT = REPO / "scenes" / "apartment" / "scene.json"


def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
    if not cond:
        failures.append(name)


if not (REPO / "robots" / "nxt-shooterbot" / "meshes" / "chassis_collision.stl").is_file():
    print("SKIP the MuJoCo world: no meshes in robots/nxt-shooterbot/meshes (make ldraw-fetch robots-lego builds them)")
    sys.exit(0)

from nxt_lab.mj_world import MjWorld
from nxt_lab.world import Box, World, WorldParams


def wall_world(distance_m, cls=MjWorld, **params):
    """A single wall whose face is at x = distance_m, the robot at the origin facing it (the 2D tests' world)."""
    wall = Box("wall", distance_m + 0.05, 0.0, 0.0, 1.0, 0.05, 5.0)
    return cls([wall], None, WorldParams(**params), (0.0, 0.0, 0.0))


def run(world, left, right, seconds, dt=0.02):
    for _ in range(round(seconds / dt)):
        world.step(left, right, dt)


# ---- straight drive: 0.3 m/s at full power -------------------------------------------------------------------------
w = wall_world(50.0)
run(w, 100, 100, 1.0)
x1 = w.pose()[0]
run(w, 100, 100, 1.0)
speed = w.pose()[0] - x1
check("full power for 2 s: 0.30 m/s over the second second, within 3 % (the wheels are velocity-driven; the slip is the contact's)",
      abs(speed - 0.3) < 0.009, speed)
check("and it goes straight: under 1 cm sideways and 0.01 rad of heading in 2 s", abs(w.pose()[1]) < 0.01 and abs(w.pose()[2]) < 0.01, w.pose())
check("the pose is (x, y, yaw) of the chassis, three floats", len(w.pose()) == 3 and all(isinstance(v, float) for v in w.pose()), w.pose())
w = wall_world(50.0)
run(w, -100, -100, 2.0)
check("reverse is reverse", w.pose()[0] < -0.5, w.pose())
w = wall_world(50.0)
run(w, 50, 50, 2.0)
check("half power is half the speed (0.15 m/s over 2 s, less its spin-up)", abs(w.pose()[0] - 0.3) < 0.02, w.pose())
w = wall_world(50.0, speed_m_s=0.15)
run(w, 100, 100, 2.0)
check("speed_m_s is a parameter: 0.15 gives half", abs(w.pose()[0] - 0.3) < 0.02, w.pose())
w = wall_world(50.0)
for _ in range(10):
    w.step(100, 100, 0.0113)
check("a step of an odd length is not lost: ten of 11.3 ms advance 0.113 s of physics, within one MuJoCo step",
      abs(w.data.time - 0.113) < w.model.opt.timestep, w.data.time)

# ---- a turn on the spot ----------------------------------------------------------------------------------------------
w = wall_world(50.0)
run(w, -100, 100, 0.5)
turn = w.pose()[2]
check("-100 / +100 for 0.5 s turns it counter-clockwise, in place (1 to 2.4 rad, under 3 cm of drift)",
      1.0 < turn < 2.4 and math.hypot(w.pose()[0], w.pose()[1]) < 0.03, w.pose())
w2 = wall_world(50.0, cls=World)
w2.step(-100, 100, 0.5)
print(f"INFO turn on the spot at -100/+100: MuJoCo {turn / 0.5:.2f} rad/s over the first 0.5 s, the 2D world {w2.yaw / 0.5:.2f} rad/s "
      f"(1.5 commanded times a slip of 0.9); the model's wheel rows are 0.14 m apart, so ideal is {2 * 0.3 / 0.14:.2f}")
w = wall_world(50.0)
run(w, 100, -100, 0.5)
check("+100 / -100 turns it clockwise", w.pose()[2] < -0.5, w.pose())

# ---- a wall stops it (direct drive: only physics holds the robot) ---------------------------------------------------
w = wall_world(1.0)
run(w, 100, 100, 5.0)
x5 = w.pose()[0]
run(w, 100, 100, 1.0)
check("driving at a wall at full power: the truth stops advancing (under 2 mm in the next second; it hops by a millimetre, stalled)",
      abs(w.pose()[0] - x5) < 0.002, (x5, w.pose()))
check("it stopped at the wall's face, the hull's 9.2 cm ahead of the centre, within 5 mm", abs(x5 - (1.0 - 0.0915)) < 0.005 and w.contact, w.pose())
check("it did not go through, nor turn or slide off", w.pose()[0] < 1.0 and abs(w.pose()[1]) < 0.01 and abs(w.pose()[2]) < 0.02, w.pose())
run(w, -100, -100, 1.0)
check("backing out works, and contact clears", w.pose()[0] < x5 - 0.2 and not w.contact, w.pose())
free = wall_world(50.0)
run(free, 100, 100, 1.0)
check("no contact in free space", not free.contact)

# ---- the ultrasonic: rangefinders in a fan, the nearest echo ------------------------------------------------------------
for metres in (0.4, 1.2345, 2.0):
    w = wall_world(metres + 0.10)       # the sensor sits 0.10 m ahead of the body's centre
    reading = w.range_cm()
    check(f"ultrasonic reads {metres} m within 1 cm of the geometry", abs(reading - metres * 100) <= 1, reading)
check("nothing in range reads 255", wall_world(5.0).range_cm() == 255)
check("the range is an integer in whole centimetres", isinstance(wall_world(1.2345).range_cm(), int))
check("one ray per us_rays, in the model", len([n for n in range(wall_world(1.0).model.nsensor)]) == WorldParams().us_rays)
check("us_rays is a parameter", wall_world(1.0, us_rays=3).model.nsensor == 3)
tilted = Box("wall", 1.0, 0.0, 0.0, 1.0, 0.05, 5.0, yaw=math.radians(20))
centre = MjWorld([tilted], None, WorldParams(us_rays=1), (0.0, 0.0, 0.0)).range_cm()
cone = MjWorld([tilted], None, WorldParams(us_cone_deg=20.0), (0.0, 0.0, 0.0)).range_cm()
check("a wall at 20 degrees: the centre ray reads its face (by hand 84.66 cm, the 2D world says 85), the cone reads a nearer echo",
      abs(centre - 85) <= 1 and cone < centre, (centre, cone))
high = MjWorld([Box("shin_high", 0.5, 0.0, 0.2, 1.0, 0.05, 5.0)], None, WorldParams(), (0.0, 0.0, 0.0))
check("a box above the sensor's height is not an echo", high.range_cm() == 255, high.range_cm())
beyond = MjWorld([Box("far", 3.5, 0.0, 0.0, 1.0, 0.05, 5.0)], None, WorldParams(), (0.0, 0.0, 0.0))
check("3.35 m of wall reads 255 at the 255 cm maximum", beyond.range_cm() == 255, beyond.range_cm())
beyond = MjWorld([Box("far", 3.5, 0.0, 0.0, 1.0, 0.05, 5.0)], None, WorldParams(us_max_cm=400), (0.0, 0.0, 0.0))
check("and 335 cm at 400", abs(beyond.range_cm() - 335) <= 1, beyond.range_cm())
apartment = MjWorld.from_scene(APARTMENT, start=(0.0, 2.0, math.pi / 2))
flat = World.from_scene(APARTMENT, start=(0.0, 2.0, math.pi / 2))
check("the apartment: the north wall from (0, 2) facing north reads what the 2D world reads, within 1 cm",
      abs(apartment.range_cm() - flat.range_cm()) <= 1 and abs(apartment.range_cm() - 84) <= 1, (apartment.range_cm(), flat.range_cm()))
check("the scene's identity is kept as the 2D world keeps it", apartment.scene_id == "apartment" and len(apartment.scene_sha256) == 64
      and apartment.scene_checksum == flat.scene_checksum and apartment.scene_path == flat.scene_path)
w = wall_world(1.0)
run(w, 100, 100, 0.5)
x = w.pose()[0]
check("the reading follows the robot: the wall is nearer by what it drove (0.9 m from the start, the sensor 0.10 m ahead)", abs(w.range_cm() - (90 - x * 100)) <= 1, (w.range_cm(), x))

# ---- reset is exact ---------------------------------------------------------------------------------------------------
w = wall_world(50.0)
run(w, 100, 60, 1.5)
w.reset((1.0, 2.0, 0.5))
check("reset(start): exactly there", w.pose() == (1.0, 2.0, 0.5), w.pose())
check("with no velocity at all, wheels at zero and the motors told zero",
      not np.any(w.data.qvel) and not np.any(w.data.ctrl) and w.tacho_deg("left") == 0.0 and w.tacho_deg("right") == 0.0 and w.data.time == 0.0,
      (np.abs(w.data.qvel).max(), w.data.time))
w.step(0, 0, 0.5)
check("and it stays there at rest, half a second on (under 0.2 mm)", np.hypot(w.pose()[0] - 1.0, w.pose()[1] - 2.0) < 2e-4 and abs(w.pose()[2] - 0.5) < 1e-3, w.pose())
run(w, 100, 100, 1.0)
w.reset()
check("reset() with no pose goes back to the start it was given", w.pose() == (1.0, 2.0, 0.5), w.pose())
try:
    World.from_scene(APARTMENT, start=(-2.5, 2.74, 0.0))
    raised = False
except ValueError:
    raised = True
try:
    MjWorld.from_scene(APARTMENT, start=(-2.5, 2.74, 0.0))
    check("a start inside a box is refused, as in the 2D world", False)
except ValueError as exc:
    check("a start inside a box is refused, as in the 2D world", raised and "inside a box" in str(exc), exc)
w = wall_world(1.0)
before = w.pose()
try:
    w.reset((0.95, 0.0, 0.0))        # inside the wall: its face is at 1.0 and the 2D world's footprint is 0.10 m round
    refused = False
except ValueError:
    refused = True
check("reset to a pose inside a box is refused, and the robot stays where it was", refused and w.pose() == before and w.start == (0.0, 0.0, 0.0), (refused, w.pose()))
w = wall_world(50.0)
run(w, 100, 100, 1.0)
a = w.pose()
w.reset((0.0, 0.0, 0.0))
run(w, 100, 100, 1.0)
check("the same drive from the same reset is the same path (deterministic)", w.pose() == a, (a, w.pose()))

# ---- tachos: the wheel joints' angles, so slip shows ---------------------------------------------------------------------
w = wall_world(50.0)
run(w, 100, 100, 1.0)
check("the sprocket's angle at 100 for 1 s reads about 900 deg (the 2D world's tacho scale), within 5 %", abs(w.tacho_deg("left") - 900) < 45, w.tacho_deg("left"))
check("both tracks count alike going straight", abs(w.tacho_deg("left") - w.tacho_deg("right")) < 5, (w.tacho_deg("left"), w.tacho_deg("right")))
w = wall_world(1.0)
run(w, 100, 100, 5.0)
t5 = w.tacho_deg("left")
run(w, 100, 100, 1.0)
check("against the wall the wheels spin on, the pose does not: the tacho counts what the truth does not (slip shows)",
      w.tacho_deg("left") - t5 > 700, (t5, w.tacho_deg("left")))
w = wall_world(50.0)
run(w, -100, 100, 1.0)
check("turning in place, the tracks count opposite", w.tacho_deg("left") < -500 and w.tacho_deg("right") > 500, (w.tacho_deg("left"), w.tacho_deg("right")))

# ---- faster than real time ---------------------------------------------------------------------------------------------
w = wall_world(500.0)
t0 = time.perf_counter()
run(w, 100, 100, 5.0)
run(w, -100, 100, 5.0)
real = time.perf_counter() - t0
factor = 10.0 / real
print(f"INFO real-time factor: {factor:.0f}x (10 s of drive and turn in {real:.2f} s, MuJoCo step {w.model.opt.timestep} s, range read each 20 ms step is not included)")
check("it runs faster than real time here (more than 5x)", factor > 5, factor)

print("MJ WORLD", "FAIL " + ", ".join(failures) if failures else "PASS")
sys.exit(1 if failures else 0)
