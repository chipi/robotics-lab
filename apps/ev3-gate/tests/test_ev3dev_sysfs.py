"""Ev3devHardware against a folder laid out as ev3dev's sysfs (docs.ev3dev.org "Motors" and "Sensors"): the ports it finds the motors by, and the tacho's
position and speed it reports. Not a brick: the file names are from the documentation. Run: make test-ev3"""

import tempfile
from pathlib import Path

from ev3test import check, ev3_gate, finish

root = Path(tempfile.mkdtemp(prefix="ev3sys-"))


def put(folder, **files):
    folder.mkdir(parents=True, exist_ok=True)
    for name, value in files.items():
        (folder / name).write_text(str(value))


put(root / "tacho-motor" / "motor0", address="outA", position=0, speed=0, count_per_rot=360)
put(root / "tacho-motor" / "motor1", address="outD", position=720, speed=540, count_per_rot=360)
put(root / "tacho-motor" / "motor2", address="outB", position=-90, speed=-180, count_per_rot=360)
put(root / "power_supply" / "lego-ev3-battery", voltage_now=7400000)

hw = ev3_gate.Ev3devHardware(left="outD", right="outB", root=str(root))
check("the ports are the letters of the addresses it was given: left D, right B", hw.ports == ["D", "B"], hw.ports)
reading = hw.read()
check("positions follow the ports, left then right", reading["positions"] == [720, -90], reading["positions"])
check("speeds are the tacho's counts per second as degrees per second, left then right", reading["speeds"] == [540.0, -180.0], reading["speeds"])
put(root / "tacho-motor" / "motor1", speed=1080, count_per_rot=720)
check("a motor with 720 counts a turn reads half the degrees per second", hw.read()["speeds"][0] == 540.0, hw.read()["speeds"])
check("the brick's own default ports are B and C", ev3_gate.FakeHardware().ports == ["B", "C"], ev3_gate.FakeHardware().ports)
finish("test_ev3dev_sysfs")
