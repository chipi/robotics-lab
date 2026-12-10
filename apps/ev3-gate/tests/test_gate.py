"""The EV3's gate against its fake hardware (RFC-0036 section 2.2): the program runs as a subprocess with --fake on a free loopback port
and is driven over the socket, as Mission Control will. Nothing here touches a brick or a motor.
Covers the methods, the lease rules, the two deadmen (measured), a dropped lease-holding connection and the range stop.
Run: make test-ev3, or python apps/ev3-gate/tests/test_gate.py (the program is found on PYTHONPATH first: tests/run_mutants.py)."""

import time

from ev3test import Brick, check, ev3_gate, finish


def is_error(reply, code=None, gate=None):
    if not (isinstance(reply, tuple) and reply[0] == "error"):
        return False
    err = reply[1]
    return (code is None or err["code"] == code) and (gate is None or err.get("data", {}).get("gate") == gate)


def wait_until(cond, seconds):
    """Seconds until cond() is true, polling every 10 ms; None when it never is within `seconds`."""
    start = time.monotonic()
    while time.monotonic() - start < seconds:
        if cond():
            return time.monotonic() - start
        time.sleep(0.01)
    return None


brick = Brick()
try:
    a = brick.wire("alice")
    obs = brick.wire("observer")        # reads and STOP, never holds the lease
    hw = lambda: obs.call("robot.state")["fake_hardware"]["duty"]       # what the motors were told

    # --- hello, who, the unknown ---------------------------------------------------------------------------------------------------
    hello = obs.call("hello", {"client": "observer"})
    check("hello names the gate and its protocol", hello == {"name": "ev3-gate", "version": ev3_gate.VERSION, "protocol": ev3_gate.PROTOCOL}, hello)
    check("who: nobody holds it", obs.call("gate.who") == {"protocol": 1, "holder": None, "lease_id": 0}, obs.call("gate.who"))
    check("an unknown method is the table's -32601", is_error(obs.call("robot.dance"), -32601), obs.call("robot.dance"))
    check("so are the NXT's recording and diagnostics methods, which this gate does not serve",
          all(is_error(obs.call(m), -32601) for m in ("robot.record.start", "robot.record.stop", "robot.diagnostics")))
    check("a line that is not JSON is -32700 (id null), one that is not an object is -32600",
          obs.raw("not json")["error"]["code"] == -32700 and obs.raw("[1]")["error"]["code"] == -32600)

    # --- no lease, no motion ---------------------------------------------------------------------------------------------------------
    r = a.call("robot.move", {"left": 40, "right": 40})
    check("a move with no lease is refused: -32000, gate no_lease, protocol in data", is_error(r, -32000, "no_lease") and r[1]["data"]["protocol"] == 1, r)
    check("and the motors were not told to go", hw() == [0, 0], hw())

    # --- acquire, move ------------------------------------------------------------------------------------------------------------------
    got = a.call("gate.acquire")
    check("acquire answers the lease", got["protocol"] == 1 and got["lease_id"] == 1 and got["expires_in_s"] == 20.0, got)
    who = obs.call("gate.who")
    check("who names the holder", who["holder"] == "alice" and who["lease_id"] == 1, who)
    check("a move by the holder sets both duty cycles", a.call("robot.move", {"left": 30, "right": -50}) == {"ok": True} and hw() == [30, -50], hw())
    st = obs.call("robot.state")
    check("state answers the duty cycles, the mode, the positions, the battery and the range",
          st["left"] == 30 and st["right"] == -50 and st["mode"] == "moving" and st["positions"] == {"left": 0, "right": 0}
          and st["battery_mv"] == 7400 and st["range_m"] is None and st["has_range"] is True and st["gyro"] == {"angle": 0.0, "rate": 0.0}, st)
    check("a wheel at zero degrees is an angle, not a missing one", st["joints"] == {"left": 0.0, "right": 0.0}, st.get("joints"))
    obs.call("fake.set", {"positions": {"left": 360, "right": -180}})
    wait_until(lambda: obs.call("robot.state")["positions"]["left"] == 360, 2.0)
    st = obs.call("robot.state")
    check("state's `joints` are the wheel motors' angles in radians by the URDF's joint names (360 degrees is 2 pi, -180 is -pi), beside the raw `positions`",
          st["positions"] == {"left": 360, "right": -180} and st["joints"] == {"left": 6.28319, "right": -3.14159}, (st["positions"], st.get("joints")))
    check("state's `motors` are the ports the wheels' motors are on (the gate's own configuration, as nxt-web's status has), the letters without `out`",
          st["motors"] == {"left": "B", "right": "C"}, st.get("motors"))
    check("state's `tacho` is the same degrees keyed by those ports, the shape the NXT's gate reports (the connector's odometry reads it)",
          st["tacho"] == {"B": 360, "C": -180}, st.get("tacho"))
    check("state's `powers` are the commanded duty cycles by joint name, percent: a power, never an angle", st["powers"] == {"left": 30, "right": -50}, st.get("powers"))
    check("a fake brick's wheels read 0 degrees per second until a test says otherwise",
          st["speeds"] == {"left": 0.0, "right": 0.0} and st["joint_velocities"] == {"left": 0.0, "right": 0.0}, (st.get("speeds"), st.get("joint_velocities")))
    obs.call("fake.set", {"speeds": {"left": 180, "right": -90}})
    wait_until(lambda: obs.call("robot.state")["speeds"]["left"] == 180, 2.0)
    st = obs.call("robot.state")
    check("state's `speeds` are the tacho's measured degrees per second, and `joint_velocities` the same in radians per second by joint name",
          st["speeds"] == {"left": 180.0, "right": -90.0} and st["joint_velocities"] == {"left": 3.14159, "right": -1.5708}, (st.get("speeds"), st.get("joint_velocities")))
    a.call("robot.move", {"left": 250, "right": -250})
    check("percent beyond 100 is held to 100", hw() == [100, -100], hw())
    check("a move that is not numbers is refused as bad_params", is_error(a.call("robot.move", {"left": "fast"}), -32000, "bad_params"))
    r = a.call("gate.keepalive")
    check("keepalive answers as acquire does", r["protocol"] == 1 and r["lease_id"] == 1, r)

    # --- a second connection -----------------------------------------------------------------------------------------------------------
    b = brick.wire("bob")
    r = b.call("robot.move", {"left": 10, "right": 10})
    check("a second connection's move is refused as held, naming the holder", is_error(r, -32000, "held") and r[1]["data"]["holder"] == "alice", r)
    check("and it did not change the motors", hw() == [100, -100], hw())
    check("its acquire is refused as held", is_error(b.call("gate.acquire"), -32000, "held"))
    check("its release is refused as not_holder", is_error(b.call("gate.release"), -32000, "not_holder"))
    check("its takeover is refused: bob is not on the list", is_error(b.call("gate.takeover"), -32000, "not_allowed"))
    b.close()

    # --- release ------------------------------------------------------------------------------------------------------------------------
    r = a.call("gate.release")
    check("release answers ok and brakes the motors", r == {"protocol": 1, "ok": True} and hw() == [0, 0], (r, hw()))
    check("the lease is free", obs.call("gate.who")["holder"] is None)
    r = a.call("robot.move", {"left": 10, "right": 10})
    check("the released session's next move is refused as lease_ended, with why", is_error(r, -32000, "lease_ended") and r[1]["data"]["reason"] == "released", r)

    # --- the takeover list --------------------------------------------------------------------------------------------------------------
    a.call("gate.acquire")
    a.call("robot.move", {"left": 20, "right": 20})
    op = brick.wire("operator-laptop")
    r = op.call("gate.takeover")
    check("a client on the takeover list takes the lease, and the motors were braked", r["lease_id"] == 3 and hw() == [0, 0], (r, hw()))
    r = a.call("robot.move", {"left": 20, "right": 20})
    check("the old holder is told it was taken over", is_error(r, -32000, "lease_ended") and "taken_over_by operator-laptop" in r[1]["data"]["reason"], r)
    op.close()
    check("the taker's connection closing frees the robot", wait_until(lambda: obs.call("gate.who")["holder"] is None, 1) is not None)

    # --- STOP without a lease -----------------------------------------------------------------------------------------------------------
    a.call("gate.acquire")
    a.call("robot.move", {"left": 40, "right": 40})
    r = obs.call("robot.stop")
    check("STOP from a connection with no lease is confirmed", r == {"ok": True, "confirmed": True, "errors": []}, r)
    check("it braked the motors and ended the holder's lease", hw() == [0, 0] and obs.call("gate.who")["holder"] is None, hw())
    r = a.call("robot.move", {"left": 40, "right": 40})
    check("the holder's next move says it was stopped by the observer", is_error(r, -32000, "lease_ended") and r[1]["data"]["reason"] == "stopped_by observer", r)
    check("STOP with nobody holding is accepted too", obs.call("robot.stop")["confirmed"] is True)

    # --- the 0.6 s deadman, measured ---------------------------------------------------------------------------------------------------
    a.call("gate.acquire")
    a.call("robot.move", {"left": 40, "right": 40})
    t0 = time.monotonic()
    took = wait_until(lambda: hw() == [0, 0], 3.0)
    check("the deadman stops the motors with no move for 0.6 s (stopped, within 0.6 s + 0.15 s)",
          took is not None and 0.55 <= time.monotonic() - t0 <= 0.75, f"{time.monotonic() - t0:.3f} s")
    st = obs.call("robot.state")
    check("the state says it: mode stopped, deadman_stop", st["mode"] == "stopped" and st["stops"]["deadman_stop"] is True, st)
    check("the lease survives the deadman: the holder can drive again", a.call("robot.move", {"left": 20, "right": 20}) == {"ok": True} and hw() == [20, 20])
    check("and a new move clears the stop flag", obs.call("robot.state")["stops"]["deadman_stop"] is False)
    # moves keep it alive
    end = time.monotonic() + 1.4
    while time.monotonic() < end:
        a.call("robot.move", {"left": 20, "right": 20})
        time.sleep(0.2)
    check("a move every 0.2 s keeps the motors going for longer than the deadman", hw() == [20, 20], hw())
    a.call("robot.stop")

    # --- a dropped lease-holding connection ----------------------------------------------------------------------------------------------
    a.call("gate.acquire")
    a.call("robot.move", {"left": 40, "right": 40})
    check("driving", hw() == [40, 40])
    a.close()                       # no release: the link is gone
    took = wait_until(lambda: hw() == [0, 0], 3.0)
    check("a dropped connection that held the lease stops the motors at once, not at the deadman (within 0.3 s)", took is not None and took < 0.3, took)
    check("and frees the lease", wait_until(lambda: obs.call("gate.who")["holder"] is None, 1) is not None)
    c = brick.wire("carol")
    c.call("gate.acquire")
    c.call("robot.move", {"left": 40, "right": 40})
    obs.call("robot.stop")
    c.close()
    check("a dropped connection whose lease had already ended changes nothing", hw() == [0, 0])
    d = brick.wire("dave")
    d.call("gate.acquire")
    d.call("robot.move", {"left": 40, "right": 40})
    e = brick.wire("erin")
    e.close()                       # a bystander dropping
    time.sleep(0.15)
    check("a bystander's connection closing does not stop the holder", hw() == [40, 40], hw())
    d.call("robot.stop")
    d.close()

    # --- the range stop ---------------------------------------------------------------------------------------------------------------------
    f = brick.wire("frank")
    f.call("gate.acquire")
    obs.call("fake.set", {"range_cm": 10})
    time.sleep(0.12)                # past the sensor's refresh
    check("the range is in the state, in metres", obs.call("robot.state")["range_m"] == 0.1, obs.call("robot.state"))
    f.call("robot.move", {"left": 50, "right": 50})
    check("forward under 15 cm is stopped", hw() == [0, 0], hw())
    st = obs.call("robot.state")
    check("and the state says obstacle_stop", st["stops"]["obstacle_stop"] is True and st["mode"] == "stopped" and st["left"] == 0, st)
    f.call("robot.move", {"left": -50, "right": -50})
    check("reversing under 15 cm is allowed", hw() == [-50, -50], hw())
    f.call("robot.move", {"left": 50, "right": -50})
    check("turning on the spot under 15 cm is allowed", hw() == [50, -50], hw())
    f.call("robot.move", {"left": 0, "right": 0})
    obs.call("fake.set", {"range_cm": 14.9})
    time.sleep(0.12)
    f.call("robot.move", {"left": 50, "right": 50})
    check("14.9 cm is under the line", hw() == [0, 0], hw())
    obs.call("fake.set", {"range_cm": 15.0})
    time.sleep(0.12)
    f.call("robot.move", {"left": 50, "right": 50})
    check("15 cm is not", hw() == [50, 50], hw())
    obs.call("fake.set", {"range_cm": 8})
    took = wait_until(lambda: hw() == [0, 0], 1.0)
    check("an obstacle that appears while driving forward stops the motors (the watchdog, within 0.2 s)", took is not None and took < 0.2, took)
    check("and the stop is the range's, not the deadman's", obs.call("robot.state")["stops"] == {"deadman_stop": False, "obstacle_stop": True}, obs.call("robot.state")["stops"])
    f.call("robot.move", {"left": -30, "right": -30})
    time.sleep(0.2)
    check("a reverse under 15 cm keeps going across watchdog ticks", hw() == [-30, -30], hw())
    obs.call("fake.set", {"range_cm": None})
    f.call("robot.stop")
    f.close()

    # --- health ------------------------------------------------------------------------------------------------------------------------
    h = obs.call("robot.health")
    check("health: ok, battery, link", h["ok"] is True and h["error"] is None and h["battery_mv"] == 7400 and h["link"] == "local" and "link_detail" in h, h)
    obs.call("fake.set", {"failing": "i2c: the sensor did not answer"})
    time.sleep(0.12)
    h = obs.call("robot.health")
    check("a hardware read that fails shows in health, with the reason", h["ok"] is False and "i2c" in h["error"], h)
    g2 = brick.wire("grace")
    g2.call("gate.acquire")
    g2.call("robot.move", {"left": 50, "right": 50})
    check("a range sensor that cannot be read refuses forward motion: unseen is not clear", hw() == [0, 0], hw())
    g2.call("robot.move", {"left": -40, "right": -40})
    check("and still allows reversing out", hw() == [-40, -40], hw())
    g2.call("robot.stop")
    g2.close()
    obs.call("fake.set", {"failing": ""})
    time.sleep(0.12)
    check("and clears when reads work again", obs.call("robot.health")["ok"] is True)
    obs.close()
finally:
    brick.stop()

# --- a gate with no gyro and no range sensor says so ------------------------------------------------------------------------------------
import ev3_gate as g  # noqa: E402

bare = g.Gate(g.FakeHardware(gyro=False, ranger=False))
bare.tick()
st = bare.call(g.Conn(), "robot.state", {})
check("with no gyro and no range sensor the state has neither", st["gyro"] is None and st["range_m"] is None and st["has_range"] is False, st)

# --- a simulated brick says which engine, and that there is no brick (the facts of Mission Control read it) -------------------------------
class SimStub(g.FakeHardware):
    """The shape of ev3_sim_mujoco.MujocoHardware as the gate reads it, with no physics."""

    fake = False
    simulated = True
    engine = "mujoco"


sim = g.Gate(SimStub())
sim.tick()
st = sim.call(g.Conn(), "robot.state", {})
hl = sim.call(g.Conn(), "robot.health", {})
check("a simulated gate says its engine in robot.state, beside simulated", st["simulated"] is True and st.get("simulator") == {"engine": "mujoco"}, st)
check("and robot.health says it is a simulator, not that it is on the brick", hl["link_detail"] == "mujoco simulator", hl)
real = g.Gate(g.FakeHardware())
real.tick()
check("the plain fake and the brick carry no simulator block; the brick's link detail is as it was",
      "simulator" not in real.call(g.Conn(), "robot.state", {}) and real.call(g.Conn(), "robot.health", {})["link_detail"] == "ev3dev, on the brick")

moved = Brick("--left", "outD", "--right", "outA")
try:
    w = moved.wire("ports")
    st = w.call("robot.state")
    check("the ports are the command line's: --left outD --right outA read as D and A", st["motors"] == {"left": "D", "right": "A"} and sorted(st["tacho"]) == ["A", "D"], st)
finally:
    moved.stop()

finish("test_gate")
