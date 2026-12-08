# ev3-gate: the EV3's gate, on the brick

One Python file, `ev3_gate.py`, that runs on a LEGO EV3 under ev3dev and serves the NXT gate's
protocol (JSON-RPC 2.0, one object per line, over TCP) so Mission Control's `ev3` adapter can drive
it ([RFC-0036](../../docs/rfc/RFC-0036-multi-robot.md) section 2.2). Standard library only, Python 3.5
syntax. Never run on a brick yet.

## On this machine, against the fake

```sh
make test-ev3            # the lease, the 0.6 s deadman, the 15 cm stop, the 3.5 syntax, the constants
make test-ev3-mutants    # each safety rule broken on a copy; every mutant must be killed
python3 apps/ev3-gate/ev3_gate.py --fake --port 8001    # a fake brick to point Mission Control at
```

## On the brick (not tried yet)

1. Flash ev3dev to a microSD card (2 to 32 GB, SDHC) and boot the EV3 from it; the LEGO firmware
   stays untouched, and taking the card out returns to it.
2. Give it a network: a USB Wi-Fi dongle ev3dev supports, or the USB cable as a network link.
3. Copy the file and run it on the link's address (there is no authentication: a network you trust):

   ```sh
   scp apps/ev3-gate/ev3_gate.py robot@ev3dev.local:
   ssh robot@ev3dev.local python3 ev3_gate.py --host 0.0.0.0 --port 8001 --left outB --right outC
   ```

4. In Mission Control's robot file (`apps/mission-control/robots.ev3/ev3-1.json`), set
   `adapter.gate` to the brick's address and port.

## What it does on the brick

- No `robot.move` for 0.6 s brakes the motors; a closed connection that held the lease brakes them.
- A range sensor (ultrasonic or IR) under 15 cm stops forward motion; turning and reversing stay
  allowed. A range sensor that cannot be read stops forward motion too.
- STOP needs no lease and is never refused.

## Not verified

The sysfs paths and modes (`tacho-motor`, `lego-sensor`, `GYRO-G&A`, `US-DIST-CM`, `IR-PROX`, the
battery's `voltage_now`) are from ev3dev's documentation; the IR percent-to-centimetre factor is
assumed; motor polarity has no invert option; Python 3.5 on ev3dev's last release is believed, not
checked. A SIGKILL leaves `run-direct` motors running (SIGTERM and Ctrl-C brake them; not tested).
