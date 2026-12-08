# EV3 two-wheel base: what to build, and what to measure afterwards

The base is jbeisser's "31313 EV3 Base Robot" (Rebrickable MOC-155950, a 21-page PDF). Its design is
his; our model of it (`robots/ev3-base/base.ldr`) is placed by hand from the pictures and is an
approximation. Two things are ours, agreed 2026-12-08: an ultrasonic sensor in front and a gyro sensor
behind, in place of the MOC's two colour sensors.

## A. The MOC as printed

Build steps 1 to 16 of the PDF as printed. Skip steps 17, 18 and 19 (the line-follower frame and its
two colour sensors). Page 21 (step 20) shows the finished MOC with those sensors; ours will differ in
front. Pins and axles are the MOC's own; our model leaves them out.

## B. Front: the ultrasonic (our addition)

Renders: `front-ultrasonic.png` (numbers below). I read hole positions from the LDraw part files and
placed the parts there; nothing here has been built, so check the fit and tell me where it fails.

Parts (LDraw numbers; all but the sensor also appear in LDraw's OMR models of set 31313, which I
checked; I did not read 31313's full inventory):

| No. | Part | LDraw |
| --- | --- | --- |
| 1 | EV3 ultrasonic sensor (45504). Not in 31313: the OMR 31313 models contain none | 95652 |
| 2 | second Technic 5x7 open frame (the frame of steps 1 and 17) | 64179 |
| 3 | 2 long pins, 3 modules (60 LDU) | 6558 |
| 4 | 2 friction pins, 2 modules | 2780 |
| 5 | 1 friction pin, 2 modules | 2780 |

How (holes counted from the front end of the frame, 1 = the frontmost row; the "left" bar is the one
on the robot's left):

1. Before step 11, lay frame 2 flat under the base frame (6) so that its rearmost row of five
   holes lies under the base frame's frontmost row of five holes (the row the front black 15-beam
   of step 12 will sit on). It points forward, 7 holes long.
2. In step 11, put the two front corner pins as 3-module pins (3) instead of the printed 2-module
   ones: each goes through the base frame, frame 2 and, in step 12, the beam. Pin 5 goes up from
   below through the middle hole of that same row (frame 2 and the base frame).
3. Lay the ultrasonic (1) on its side on the left bar of frame 2: its three-hole strip lies on holes
   3, 4 and 5 of the bar counted from the rear row (the rear row is hole 1, and is under the base
   frame). The sensor's body goes inward, through the frame's opening (the opening is 3 holes wide,
   the sensor 2.3 cm thick), the eyes forward, one above the other. Put pins 4 in holes 3 and 5 (the
   round holes of the strip); the middle hole is an axle hole and stays empty.

The eyes end 76.6 mm ahead of the wheel axle and 52 mm above the floor in the model.

## C. Back: the gyro (our addition)

Renders: `rear-gyro.png`. The page's plan (the gyro on the two 15-beams or under the brick) does not
fit: under the brick there is 2 cm between the beams and nowhere to hang a sensor that is 3 cm high,
and the gyro's mounting strip has its holes sideways, so it cannot be pinned flat on a flat beam. The
mount below puts it behind the brick, on the black 9-beam of step 7, with its axis vertical.

| No. | Part | LDraw |
| --- | --- | --- |
| 1 | EV3 gyro sensor (45505). Not in 31313 | 99380 |
| 2 | Technic cross block 1x2 (axle/pin) | 6536 |
| 3 | Technic axle, 3 long | 4519 |
| 4 | friction pin, 2 modules | 2780 |
| 5 | the black 9-beam of step 7 | 40490 |

1. Put block 2 on the 9-beam (5), its pin hole over the middle hole (5th of 9) and its axle hole
   behind the beam, pointing across the robot. Pin 4 goes down through the block and that hole.
2. Slide axle 3 through the block's axle hole and then through the gyro's middle (axle) hole, the gyro
   on the robot's left of the block. The gyro lies with its top face (the arrows) up, its cable
   socket to the back.

I did not check that the block's pin hole is the one over the beam rather than the axle hole; if the
two are the other way round, turn the block over. With the strip held by one axle only, the gyro may
turn about it: say so, and we add the strip's outer holes.

## D. Ports

| Port | What | Why |
| --- | --- | --- |
| B | left motor | the education convention, assumed: the PDF shows no cables |
| C | right motor | same |
| 2 | gyro | our choice |
| 4 | ultrasonic | our choice |

The brick's A to D face is on the robot's right, the 1 to 4 face on its left, as in step 20.

## E. Measure after building

- the wheel diameter and width (the model assumes 56 mm and 28 mm, an estimate from the PDF)
- the distance between the two wheel centres (the model has 98.4 mm)
- the total mass on a kitchen scale, with batteries and both sensors (the model assumes 0.85 kg)
- the ultrasonic's height above the floor and how far it is ahead of the wheel axle (52 mm, 76.6 mm)
- how far the ball caster is above the floor with the wheels down (the model: 1.6 mm)

## Renders

`step20-view.png`: the whole model from about the angle of page 21. Matches: the wheels, the two
motors' hubs, the brick and its A to D and USB faces, the black beams and the rear motor vents.
Differs: the front (ours is a flat frame with a sensor on its side, the MOC's is two hanging colour
sensors), the wheel (a plain cylinder), the missing pins and cables. `render.py` makes them
(`apps/nxt-web/.venv/bin/python docs/wip/ev3-base/render.py -h`).
