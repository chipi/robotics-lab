# Mission Control: see a robot's state, give it goals, stop it

**Provisional guide.** Written from the code and from running the steps below against the fake
robot, on scratch ports and a scratch state folder. It has not been checked on a real robot or the
simulator; see [Limits](#7-limits-of-this-provisional-guide).

## 1. Purpose

Mission Control (`apps/mission-control`) is the one place where you operate the lab's robots. It
shows each robot's state and whether it is fit to run, lets you describe a place and give the robot
a goal in it, shows the goal run as it happens, and carries the STOP button that always works. It
sits between you and a robot's own software: every robot speaks the same small API to it, so the
page and the commands look the same whichever robot is behind them
([RFC-0014](../rfc/RFC-0014-mission-control.md)).

It does not draw the replay of a run. That is the Observatory, which opens the run a goal left
behind ([the Observatory guide](observatory.md)).

## 2. Key use cases

- Check that a robot is ready before a run: online, nobody else holds it, battery, alarms, settings.
- Give it a goal: go to a point, go to an object or area, explore, take an inventory.
- Describe a place once: a site, with areas you draw on its map, reused by later goals.
- Watch a goal run: elapsed time, distance left, the decisions the robot took, its alarms.
- Stop one robot, or every robot, at any moment.
- Read and compare a robot's settings (its profile) and which software modules it runs.

## 3. Concepts

- **Robot:** one robot file in the robots folder, with an id (`duck-1`), a label and a kind.
  *Online* is measured: the robot answered recently. It is never a flag.
- **Profile:** the robot's settings (limits, locomotion, sensors, alarms' thresholds), kept as
  versions. A robot has a *variant* (`sim` or `real`) that overrides some values. Only robots whose
  file names a registered robot have one; the plain fake robot has none.
- **Readiness:** one verdict (`ready`, `busy`, `check first`, `not ready`, `not known`) from named
  checks. `busy` is a robot held by its own goal run: not a fault, but not ready for another run
  either. A lease held by anyone else is `check first`. An unknown check is not a pass, and the
  worst check decides.
- **Site and area:** a site is a place; a robot is at one site at a time. An area is a polygon you
  draw on the site's map and name ("Kitchen"). A robot never creates one.
- **Map:** a site holds any number of stored maps (a floor plan you imported, a map file from
  ROS tools) and at most one *default*. A run can plan on one of them before the robot has been
  there (a *prior map*): the Goal panel's Map choice picks it and the run needs a start pose you
  place on it. A map never changes after it is stored; a revision is a new map.
- **Goal:** what you ask for (a *point*, *go to object*, *go to area*, *explore*, *inventory*), with
  optional "must not" guardrails (contact, fall, stuck), a speed limit and a time limit. *Expect
  reach/refuse* says which outcome you predict, and the run reports whether it matched.
- **Goal run:** one attempt at a goal. It ends `reached`, `cancelled`, `refused`, `stalled`,
  `timeout` and so on. A goal a robot cannot take is a run in the state `refused`, not an error.
- **Lease:** one driver holds a robot at a time. The page does not drive; a goal run holds the
  lease while it moves the robot, and an API client can take it.
- **STOP:** always accepted, needs no lease, ends the holder's lease and sends the robot a zero
  move. The reply says whether the robot *confirmed* it.

## 4. Start it

From the repo root. Use your own scratch state folder and a spare port; the default state folder
is the workstation's.

```sh
make control-run CONTROL_PORT=18160 CONTROL_STATE=$HOME/scratch/control-state
```

This serves `http://127.0.0.1:18160/` in the foreground with the fake robot only
(`apps/mission-control/robots.example`). There is no login; the tailnet is the authentication
([API contract](https://github.com/chipi/robotics-lab/blob/main/apps/mission-control/CONTRACT.md)).
Ctrl-C stops it. `make control-up` runs it in Docker instead.

The shots below use a second robot, a registered robot driven by the fake adapter, so the profile
pages have something to show. Put the files in a scratch folder:

```sh
mkdir -p $SCRATCH/robots $SCRATCH/state
cp apps/mission-control/robots.example/fake-1.json $SCRATCH/robots/
echo '{"id": "duck-1", "robot": "duck", "variant": "sim", "adapter": {"type": "fake"}}' > $SCRATCH/robots/duck-1.json
cat > $SCRATCH/installation.json <<EOF
{"installation": 1, "state": "$SCRATCH/state",
 "robots": {"duck": {"registration": "$PWD/robots/duck/registration.json", "variant": "sim"}}}
EOF
cd apps/mission-control
ROBOTICS_LAB_INSTALLATION=$SCRATCH/installation.json \
  uv run --frozen mission-control serve --robots $SCRATCH/robots --state $SCRATCH/state --port 18160
```

Run `make control-sync` once first. To have Mission Control and the Observatory on one address,
start the Observatory with `OBSERVATORY_CONTROL=http://127.0.0.1:18160` and open
`http://127.0.0.1:<observatory port>/control/` ([Observatory guide](observatory.md#4-start-it)).

## 5. Walkthrough (fake robot)

The shots come from `make screenshots-guides GUIDE_APPS=mission-control`, which starts its own
Mission Control and Observatory on free ports.

1. **Open the page and read the robot list.** Each card shows online, lock holder, mode, battery,
   pose and site. The top bar has STOP ALL and the STOP of the selected robot at all times.
   Below the list are the Goal form, the Map, the Goal runs and the Areas.

    ![The robots overview](../assets/screenshots/guides/mission-control/01-robot-list.png)

2. **Open a robot's page** (the card's link, or `#robot/duck-1`). The Overview tab has
   *Readiness*: each named check with its value. The verdict is `check first` for a warning (a
   robot held by someone, or one that declares no guardrail at all, neither its own limits nor
   any it can enforce), and an unknown is not a pass. *Alarms, last 60 s* lists what the
   robot's software flagged; a major or critical alarm makes the robot not ready for 60 s.
   *Parts* lists the robot's subsystems; the fake reports no state for them.

    ![A robot's page: readiness, alarms, parts](../assets/screenshots/guides/mission-control/02-robot-readiness.png)

3. **Body tab.** The robot drawn from its description, posed from its joints. Each part has a dot
   on the model, a traffic light (green ok, yellow no data or a minor alarm, red a major alarm);
   labels with leader lines name the parts, and the Labels button hides them; a legend in the
   corner of the view names the three lights. Point at a dot, label, tile or the model to light
   the part (orange; the rest of the body turns see-through) and see its angle, target and
   current; click to pin it in the **part sheet** beside the view: its angle in rad and degrees (a
   continuous joint, a track or a wheel, is wrapped to a turn with the whole turns beside it:
   `+2.339 rad · +134.0° · 50 turns`; its trace is the raw angle, unwrapped),
   target and error, the URDF limits with the angle on them, velocity and current, a 20 s trace of
   angle and target, its chain, hardware, meshes and the alarms of the last minute. Each value
   says where it comes from (LIVE from the robot's state, DESCRIPTION from `robot.urdf`, PROFILE)
   and what the robot does not send says NOT YET. A strip of tiles under the view lists every
   part. A joint with a recent alarm also changes colour on the model. This needs the robot's
   meshes on the machine (`make robots`); without them the Overview card says so and nothing is
   drawn. A wheeled or tracked robot has no joints in that sense: a motor the profile names
   (`joints.names`) is a *motor*, a wheel or idler it does not name has no motor and no encoder
   and says so, and the part list is titled Motors.

    ![The Body tab](../assets/screenshots/guides/mission-control/03-robot-body.png)

    The picture is the guides' fake duck, not a real one: its stance, angles, targets, velocities
    and currents are made up for the shot (they are not a walk). The duck here runs the sim
    variant, where the current is the simulator's actuator force, a stand-in for a servo's
    current: it is tagged "sim stand-in (actuator force)" and shown as "sim force", never as mA.
    A real duck's current is in mA.

4. **Modules tab.** The software modules the profile names (locomotion, sensors, localisation)
   with their configured values for the running variant. Mission Control is not told what a module
   does during a run, and the page says so ("live state not reported").

    ![The Modules tab](../assets/screenshots/guides/mission-control/04-robot-modules.png)

5. **Settings tab.** Every tunable block of the profile, with the base value, what the running
   variant changes and the real variant's value. Edit, save as the next version, go back to an
   older version, compare, export and import are here. Saving needs the installation file to name
   the version store; the notice at the top says so when it does not (as here, in this scratch
   setup, so nothing was saved).

    ![The Settings tab](../assets/screenshots/guides/mission-control/05-robot-settings.png)

6. **Create a site and draw an area.** Back on the overview: open *New site*, give a name and kind,
   Create site, then pick it in the Site list. *Draw an area*, tap three or more corners on the map,
   name it and Save area. The site's dock is set by the robot's first run.

    ![A site with an area being drawn](../assets/screenshots/guides/mission-control/06-site-and-area.png)

7. **Set a goal.** Tap the map: the goal becomes a *Point* with that x and y (site frame, metres).
   The other kinds are in the Goal list; *Say it in words* + Plan proposes goals from text, which
   you read back and run (it needs an LLM planner configured, or a phrase the built-in matcher
   knows). Nothing runs until you press **Run now**. *Save to library* keeps the goal for later.

    ![A point goal on the map](../assets/screenshots/guides/mission-control/07-goal-form.png)

8. **Watch it.** Run now starts goal run #1. The robot is held by its navigator (lock, mode
   `moving`), the map fills in as it explores, and the Goal runs panel shows elapsed time, distance
   left, the area it is in, and a log of its decisions.

    ![Run #1 under way](../assets/screenshots/guides/mission-control/08-run-under-way.png)

9. **See it end.** The run reaches the point: state `reached`, "as expected yes". *Save to
   library* turns the run's goal into a library entry. The *Watch* link opens the run in the
   Observatory, but the fake robot records no Observatory run, so here it is disabled
   ("no Observatory run key").

    ![Run #1 reached](../assets/screenshots/guides/mission-control/09-run-reached.png)

10. **Press STOP.** Start a second goal far away, then press **STOP duck-1** in the top bar
    (**STOP ALL** for every robot; Ctrl+K opens a palette whose first verbs are the same two). The
    robot stops, the lease ends, the toast says it was stopped (or that it could not be confirmed),
    and run #2 ends `cancelled`, "stopped by page", as expected no. *Cancel run* in the run's
    panel ends only the goal; STOP is the one that always works.

    ![STOP ends run #2](../assets/screenshots/guides/mission-control/10-stop.png)

11. **See the run in the Observatory.** With the two apps on one address, the top bar gains an
    Observatory link and a goal run's *Watch* and each alarm's *Open in the Observatory at this
    moment* open the run at that time. This step was not run here: the fake robot writes no run, so
    there is nothing to open. The shared address itself was checked (the Observatory serves this
    page at `/control/`):

    ![Mission Control behind the Observatory](../assets/screenshots/guides/observatory/11-shared-address.png)

12. **Bring a map to a site.** In the *Maps* panel, *Import a map*. A map file (the `.yaml` and
    the `.pgm` it names, as ROS's `map_saver` writes them) is chosen together and imported as it
    is. A picture of a floor plan (PNG or JPEG; a PDF must first be saved as a picture) opens the
    floor plan steps: click the two ends of a length you know and type how long it is, click the
    map's origin, optionally a point along +x (else +x is the picture's right), and a point inside
    the flat. *Preview* draws the result over the picture: walls are the dark pixels, the free
    space is filled from your point up to the walls (a gap in an outer wall lets it leak, and the
    preview says so; the import refuses it unless you tick *import anyway*), and everything else is
    unknown. *Import* stores it with the picture and your marks. Every dark pixel is a wall, a
    drawn door swing (the arc and its leaf) included, so a doorway drawn with its swing is closed
    and the leak check cannot see it: erase the door arcs from the picture, or lower *wall darker
    than*, before you import.

    ![The floor plan steps with the preview over the picture](../assets/screenshots/guides/mission-control/19-floor-plan-import.png)

    The map's frame is the picture's origin until you *Place* it: its x, y and turn in the site's
    frame, drawn over the shown map as you type. *Show* and the *Stored map* choice beside the Site
    choice draw a map under the areas and objects. The *Stored map* choice shows a map; the Goal
    panel's *Map* chooses what the run plans on (picking a map there shows it here, not the other
    way round). *Make default* is the map a run takes when it
    names none; *Retire* hides it (the files stay, since a run names its map by a hash). *Into a
    new site* makes the site and its map in one step (an ad hoc site: a name and a file), and puts
    the selected robot there if its box is ticked.

    ![The stored map of the apartment, placed in the site's frame](../assets/screenshots/guides/mission-control/20-maps-panel.png)

    The shots in this step use Mission Control as a process of its own with the fake robot. A
    prior-map run on the simulated NXT, and the Observatory's read of it, is checked by
    `tests/test_floor_plan_sim.py`, not shown here.

## 6. Where to go next

- [The Observatory guide](observatory.md): replay the run a goal leaves.
- [Architecture](../architecture.md), "Mission Control": how a goal flows.
- [RFC-0014](../rfc/RFC-0014-mission-control.md): the API, goals, sites and areas.
- [RFC-0017](../rfc/RFC-0017-robot-access.md): who may watch, who may drive, one driver at a time.
- [RFC-0024](../rfc/RFC-0024-one-platform.md): why the two apps share an origin and a look.
- [API contract](https://github.com/chipi/robotics-lab/blob/main/apps/mission-control/CONTRACT.md):
  every call, status code and event.

## 7. Limits of this provisional guide

- Every step ran against the **fake robot** (a point that moves) in headless Chromium. Nothing
  touched the simulator or a real robot, so the real navigator, the *Simulator first* rehearsal,
  real-robot refusals (`real_runs_not_allowed`) and real STOP timing are read, not run.
- The floor plan steps ran on the simulated apartment's plan (walls and the stairs drawn from its
  scene file), not on a real flat's plan, a photographed one, a PDF or a plan with a scale bar; a
  real plan's scale is only as good as the length you measure on it.
- Not run: the Calibration tab, saving or importing a profile version (the scratch setup has no
  version store), Export site and Import site, the LLM planner, access tokens
  (`--require-tokens`), the MCP server, the Docker image (`make control-up`), the phone layout and
  the light theme, and the Observatory links from a run (the fake records no run).
- The local controller (`rules@1`) has no settings block of its own, and the Modules tab says so;
  a run may pick another controller (`lab-challenge --local-controller`), which this page does not
  show.
- The numbers (battery, poses, durations) are the fake's and are invented.
- Screenshots are dark theme, 1440 wide.
