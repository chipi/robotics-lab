# The Pi module for the LEGO robots: what to buy, and in what order

**Date:** 2026-12-08. **Asked by the operator:** "I am keen to buy extra sensors I would need and a
Pi to make it work and add non-LEGO sensors, so we can maybe make a plan there." A proposal; nothing
is bought or built.

**Builds on:** [RFC-0025](../rfc/RFC-0025-mvp1-to-mvp2.md) section 3.10 (the NXT with a Pi module,
the third robot shape) and question 16, [RFC-0036](../rfc/RFC-0036-multi-robot.md) (more than one
robot), [NXT-MVP1.md](NXT-MVP1.md) (the link: USB, then Bluetooth, then the Pi),
[RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md) (the navigator for any robot; it carries the
NXT's goals and the capability plugins) and [RFC-0039](../rfc/RFC-0039-lego-sensor-kits.md) (the
sensor kits, in sim and on the floor).

**Updated 2026-12-08, later the same day:** the lidar is ordered, and the operator chose the
recommended option for the first map source: the RPLIDAR C1 with SLAM Toolbox first, the 8x8 with
mapd second (see "The depth sensor" and "Order"). The text below that says otherwise is marked.

## What is decided already

- The NXT gets a Pi module with its own sensors beside the brick's, each declared in the profile
  with its source (RFC-0025 section 3.10).
- **The Pi carries a depth sensor and the NXT maps with mapd, the duck's path** (the operator,
  2026-11-24, RFC-0025 question 16). The recommendation then was a 2D lidar and SLAM Toolbox; the
  operator chose depth. The sensor model, its price and the Pi's CPU headroom for mapd were left
  unchecked. **Order amended 2026-12-08:** the C1 with SLAM Toolbox first, then the 8x8 with mapd
  (RFC-0025 question 16 carries the dated note); both stay allowed, by sensor
  ([RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md) D10, [RFC-0039](../rfc/RFC-0039-lego-sensor-kits.md)).
- Left to the operator when the module is designed: its hardware, its sensors, its link to the
  brick, and where the connector runs (RFC-0025 section 3.10, "Not covered").

## What the operator has (2026-12-08)

- An NXT 2.0 (the Shooterbot set) and an NXT education set. The education set (9797) is believed to
  add an ultrasonic, a light, a sound and two touch sensors; not checked against the box.
- An EV3 with a gyro sensor. Which set is not stated; the gyro is what matters for heading.
- **The Pi, ordered 2026-12-08:** a Raspberry Pi 5 8 GB starter set (case, 32 GB microSD with Pi
  OS, the 27 W supply, HDMI cable; EUR 212), with the Active Cooler (EUR 6.99) and a 64 GB microSD
  (EUR 9.95). The 64 GB card is the Pi's; the set's 32 GB card is the EV3's ev3dev card (ev3dev
  takes SDHC, up to 32 GB). The cooler because ROS 2 and SLAM Toolbox are a sustained load and the
  Pi 5 throttles when hot. Not taken: the RTC battery (network time keeps the clocks together),
  passive heatsinks, the 128 GB card.
- **An NVIDIA Jetson Orin Nano Super developer kit, arriving in a few days (the operator,
  2026-12-08).** 8 GB, a GPU, power modes of about 7 to 25 W, by NVIDIA's announcement (not
  verified here; nor its weight, nor which JetPack and Ubuntu it ships with, which decides whether
  ROS 2 Jazzy runs natively or in a container). What it is for is open: RFC-0039 question 5 and
  RFC-0025 question 28.

## The depth sensor: three options

| | A. VL53L8CX, 8x8 time of flight | B. 2D lidar (RPLIDAR C1) | C. A depth camera (OAK-D Lite class) |
| --- | --- | --- | --- |
| What reads it | mapd, as it reads the duck's (RFC-0002: the duck's depth sensor is a VL53L8CX, 8x8 zones over 45 degrees, about 15 Hz) | SLAM Toolbox, the Burger's path (RFC-0025 3.9), not mapd | mapd only after a new step from a depth image to its grid (not built) |
| New code for mapping | none beyond the Pi's driver and the connector (mapd's input is this sensor's) | the Burger's mapper path, which MVP 2 builds anyway | the projection step, plus the camera's own stack |
| Price seen 2026-12-08 | USD 24.95 (Pololu 3419); ST's SATEL-VL53L8 GBP 17.99 | USD 69 to 99 (DFRobot, Waveshare, RobotShop, Yahboom) | not checked |
| Weight and power | grams, 3.3 V on I2C | about 110 g by the makers' pages (not verified), USB | heavier, USB 3; the Pi 5's load not measured |
| Fits the decision | yes: a depth sensor, mapd | was "no: the recommendation the operator did not take"; since 2026-12-08 it is the first map source | yes, at the most cost |

**Superseded 2026-12-08: B first, then A.** The operator ordered the C1 and chose the recommended
option: SLAM Toolbox is the Burger's path, built once for both robots (RFC-0039; RFC-0025 question
16). The recommendation as written that morning:

**Recommendation: A first.** It is the cheapest, it is the decision as recorded (depth, mapd), and
it reuses the duck's whole mapping path, so the NXT tests the navigator split (RFC-0025 step 3) on a
sensor whose model mapd already knows. Its limits are the duck's: 45 degrees and about 4 m, "a cane,
not a lidar" (RFC-0002). Buy two if the front and one side are wanted; whether mapd fuses two is
not checked. Keep B in mind for the Burger comparison; C waits until a camera is chosen for the
Burger too (RFC-0025 step 11), so one image path serves both.

## The buy list

| Item | For | Price seen 2026-12-08 | Need |
| --- | --- | --- | --- |
| Raspberry Pi 5, 4 GB | the Pi module: the depth sensor, nxt-web on USB to the brick, the connector | USD 110 (8 GB: 175; prices rose through 2026 with memory) | yes; 4 GB is believed enough for mapd and the connector, not measured |
| VL53L8CX carrier (Pololu 3419) | depth for mapd (option A) | USD 24.95 | yes, one or two. **Bought 2026-12-08 instead:** a CosyCaya VL53L8CX breakout from Amazon.nl, EUR 30.04 (the one in stock with Prime); I2C or SPI by a select pin; no datasheet, its VIN range and I/O levels not verified: 3.3 V from the Pi until checked |
| A USB-C power bank that gives 5 V at 5 A, or a Pi UPS board | the Pi on the robot | not checked | yes; the Pi 5 asks for 5 A for full USB current |
| microSD cards, 32 GB, two | the Pi's system; ev3dev for the EV3 (2 to 32 GB, SDHC) | not checked | yes |
| A USB Wi-Fi dongle ev3dev supports | the EV3's network (it has no Wi-Fi) | not checked; which dongles ev3dev supports today is not checked | yes for the EV3, unless the USB cable is the link |
| An IMU on the Pi (a BNO085 class board) | the NXT's heading (the EV3 has its gyro) | not checked | later: odometry first, measured |
| RPLIDAR C1 | option B, now the first map source: SLAM Toolbox on the Pi, the Burger's path (RFC-0039) | USD 69 to 99 (EUR 80 to 90 with VAT in the EU, 2026-12-08) | **ordered 2026-12-08** |

Mounting the Pi, the battery and the sensor on Technic beams is not designed; a printed plate or
Technic-hole brackets are both possible.

### Power, with every planned sensor on board (2026-12-08)

The operator plans a Pi 5 8 GB with ROS 2 and SLAM Toolbox on the robot, the lidar, a depth
camera (option C) and a Camera Module 3.

| Load | At 5 V | Source |
| --- | --- | --- |
| Pi 5 with the Active Cooler | up to about 10 W | an estimate, not measured |
| OAK-D Lite class depth camera | 4 W typical, 4.5 W max, spikes of 2 W | Luxonis's datasheet |
| RPLIDAR C1 | 1.15 W, 230 mA | SLAMTEC's datasheet |
| Camera Module 3 | about 1 W | not checked |
| VL53L8CX | small | |
| Total | about 17 W, about 3.4 A | |

- A Pi 5 on a 5 V/3 A supply limits its USB ports to 600 mA together: enough for the lidar, not
  for the depth camera. On the official 27 W supply (5 V/5 A) the limit is 1.6 A.
- On the robot: a power bank with two USB-C outputs of 5 V/3 A each, 20,000 mAh or more. One feeds
  the Pi; the other feeds the depth camera through a USB Y-cable (power from the bank, data from
  the Pi), as Luxonis recommends for Pi hosts. Whether a bank cuts out at a low load is not checked.
- At the desk: the official 27 W supply; a 5 V/3 A charger works without the depth camera.
- No Wi-Fi dongle for the EV3: the Pi on the robot reaches the brick over USB (ev3dev's USB
  networking), and before the Pi, the workstation does.

## Order

1. The EV3 on ev3dev (the microSD card and the dongle): the gate against a fake first (RFC-0036
   section 2.2), then on the brick.
2. The Pi with the RPLIDAR C1 on the bench: SLAM Toolbox's map from its scan (RFC-0039 step 5;
   decided first, 2026-12-08), then the VL53L8CX: frames at the rate mapd expects, checked against
   the duck's sensor model (KNOWN-ISSUES K34 is about that model).
3. The Pi on the NXT: nxt-web on the Pi over USB, the connector reachable by address (RFC-0025
   section 3.8), the sensors declared per source in the profile.
4. The NXT with our navigator: [RFC-0038](../rfc/RFC-0038-navigator-for-any-robot.md) step 10 (in
   MuJoCo, with the ultrasonic) before the Pi, which supersedes RFC-0025 step 6 for the LEGO robots.

## Not checked

- The education set's contents, and which EV3 set the operator has.
- The Pi 5's CPU headroom for mapd, the connector and nxt-web together.
- Whether mapd takes two 8x8 sensors.
- Any price not in the table's "seen" column, and every price for the operator's country.
- ev3dev's supported Wi-Fi dongles today, and its Python version (believed 3.5).

Prices from: [Pololu 3419](https://www.pololu.com/product/3419),
[RS, SATEL-VL53L8](https://uk.rs-online.com/web/p/sensor-development-tools/2734920),
[Engadget on the Pi 5's prices](https://engadget.com/2332116/raspberry-pi-5-price-increase),
[DFRobot RPLIDAR C1](https://www.dfrobot.com/product-2803.html),
[Waveshare RPLIDAR C1](https://www.waveshare.com/rplidar-c1.htm).
