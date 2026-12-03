"""The time axes of a run, from the files alone: truth t, sim_time, wall_ns, the record's t, and how they map.

    nice apps/observatory/.venv/bin/python scripts/stabilize/axes.py baseline-floor-loaded/rep1/ch31-s304 [truth_t ...]

Prints, for the run: the record's clock start, the truth log's first wall stamp, the constant offset between the truth t axis and the
record's t axis (and how much it moves over the run), the sim clock's offset, and for each truth_t asked: the sample's three times.
The record's own clock is defined by its first record's started_at_ns: a record t is (wall_ns - started_at_ns) / 1e9.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from common import DEFAULT_DATA, DEFAULT_RAW, discover


def main():
    runs = discover(DEFAULT_RAW, DEFAULT_DATA, sys.argv[1])
    for r in runs:
        base = r.started_ns()
        tr = r.truth
        off = [((x["wall"] - base) / 1e9) - x["t"] for x in tr]
        print(r.rel)
        print(f"  record clock starts at wall {base} ns (its first record 'run' t=0)")
        print(f"  first truth sample: t {tr[0]['t']}  sim_time {tr[0]['sim']}  wall-base {(tr[0]['wall'] - base) / 1e9:.4f} s")
        print(f"  record t - truth t: min {min(off):.4f} max {max(off):.4f} s over {len(tr)} samples (a constant offset, the first truth sample's lateness)")
        if tr[0]["sim"] is not None:
            so = [x["sim"] - x["t"] for x in tr]
            print(f"  sim_time - truth t: min {min(so):.3f} max {max(so):.3f} s (the simulator's 7 s of settling before the log starts; drifts by the rtf)")
        for a in sys.argv[2:]:
            q = float(a)
            k = min(range(len(tr)), key=lambda i: abs(tr[i]["t"] - q))
            x = tr[k]
            print(f"  truth t {x['t']}: sim_time {x['sim']}, record t {(x['wall'] - base) / 1e9:.4f}")
        if r.record:
            for t, p in r.alerts():
                print(f"  record event at t {t} phase {p.get('phase')} says truth_t {p.get('truth_t')} -> sample's record t "
                      f"{(min(tr, key=lambda x: abs(x['t'] - p.get('truth_t', 0)))['wall'] - base) / 1e9:.4f}")
        print(f"  result.json proximity: {r.result.get('proximity')}")


if __name__ == "__main__":
    main()
