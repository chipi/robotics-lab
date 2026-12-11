"""The contact source a host kind has (RFC-0028 step 3, ADR-0029): which one the host can give, what it is called, its time
resolution, and how the robot's checker is run. What a source's reading means for a run's verdict is the runner's (outpost_runner.contact).

A source, best first, for the duck: the simulator's own touches (Pollen's body server with robotics-lab's touches patch, polled with
every truth sample), else MuJoCo's collision on the recorded poses, run after the run with the MuJoCo python of the host's
microduck_rl checkout, else none. The NXT's is the footprint circle, its body.

The checker's script is the robot's, so the runner gives its path (simhost imports no other package)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# the body server's physics step: microduck_rl's sim/body_server.py `TIMESTEP = 0.005`, which the touches patch
# (robots/duck/sim/patches/body-server-touches.patch) checks after every `mj_step`
SIM_STEP_S = 0.005


@dataclass
class Source:
    by: str                        # what it is called in a result: "simulator", "mujoco" or "circle"
    step_s: float                  # its time resolution: a touch shorter than this can be missed
    command: list | None = None    # the checker's argv, run on a run's folder after it (--json); None: no checker on this host
    floors: frozenset = frozenset()     # the scene's floor geoms: a touch of one is the feet standing, not a contact
    touches: list = field(default_factory=list)    # the run's touches into anything else, as poll took them
    floor_samples: int = 0         # the samples with a touch of a floor: none at all in a run means the touches op is dead

    def poll(self, s) -> list:
        """Take a truth sample's touches (`Sample.touches`, None when the body server has no such op). Each one into something that is
        not a floor is kept with its time on the run's clock: the sample's, less how long before it in the simulator's time. Returns
        the kept ones, which the run's truth log writes."""
        kept = [x for x in s.touches or () if x["other"] not in self.floors]
        self.floor_samples += len(kept) < len(s.touches or ())
        for x in kept:
            back = s.sim_time - x["first_t"] if s.sim_time is not None else 0.0
            self.touches.append({**x, "t": round(s.t - back, 3), "sample_t": s.t})
        return kept


def checker_command(host, script, obstacles) -> list | None:
    """The robot's checker run with the host's MuJoCo python (the one in its microduck_rl checkout), else None when the host has no
    such python or the robot no such script."""
    py = Path(host.microduck_rl) / ".venv" / "bin" / "python"
    if script is None or not (py.exists() and Path(script).exists()):
        return None
    return [str(py), str(script)] + (["--obstacles", ",".join(sorted(obstacles))] if obstacles else [])


def duck(host, sampler, obstacles=(), floors=(), checker=None) -> Source | None:
    """The duck's: the simulator's touches when the sampler found the op (the checker, if the host has one, still runs for the gaps),
    else the checker on the recorded poses, at the sampler's period (the poses are the samples), else none."""
    command = checker_command(host, checker, obstacles)
    if sampler.touching:
        return Source("simulator", SIM_STEP_S, command, frozenset(floors))
    if command:
        return Source("mujoco", sampler.period, command, frozenset(floors))
    return None

