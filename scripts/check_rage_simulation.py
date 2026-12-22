"""Monte Carlo check of `combat.rage.distribution` (#363): the same rules simulated event by event, no client data needed.

PYTHONPATH="pob2-optimizer;scripts" python scripts/check_rage_simulation.py --json docs/evidence/CHARGES-ECONOMY/rage-simulation.json"""
import argparse
import json
import random
import sys

from pob2opt.combat import rage

LOCKOUT = 0.5
TOLERANCE = 0.002  # largest accepted difference of one probability
# maximum, hits per second, Rage per hit, chance to gain to maximum, hits taken per second, Rage when hit, loss per minute, delay, lose all
CASES = [(30, 0.3, 3, 0.0, 0.0, 0, 300, 4.0, False),
         (30, 0.3, 3, 0.0, 0.5, 0, 300, 4.0, False),
         (30, 2.0, 1, 0.0, 0.0, 0, 300, 4.0, False),
         (20, 0.2, 2, 0.0, 0.3, 3, 300, 2.0, False),
         (10, 0.4, 2, 0.2, 0.2, 0, 600, 1.0, False),
         (10, 1.0, 3, 0.0, 0.0, 0, 300, 4.0, True)]
NAMES = ("maximum", "hits_per_s", "rage_per_hit", "to_maximum", "hits_taken_per_s", "rage_when_hit", "loss_per_minute", "delay_s", "lose_all")


def simulate(m, hits, gain, to_max, taken, when_hit, loss_per_minute, delay, lose_all, seconds, seed):
    """The share of time at each Rage count over `seconds` of simulated events."""
    rnd = random.Random(seed)
    tau, rate = 60.0 / loss_per_minute, hits + taken
    t, level, reset, gained = 0.0, 0, 0.0, -1e9
    held = [0.0] * (m + 1)
    while t < seconds:
        end = t + rnd.expovariate(rate)
        lost, due = 0, reset + delay + tau  # losses since the last reset, the time of the next one
        while due <= t:
            lost, due = lost + 1, due + tau
        while t < end:
            if lost >= level:
                held[0] += end - t
                break
            stop = min(end, due)
            held[level - lost] += stop - t
            t = stop
            if t >= due:
                lost, due = lost + 1, due + tau
        t = end
        level = max(0, level - lost)
        dealt = rnd.random() < hits / rate
        add = gain if dealt else when_hit
        if add > 0 and t - gained >= LOCKOUT:
            level = m if dealt and rnd.random() < to_max else min(m, level + add)
            level = 0 if lose_all and level >= m else level
            reset = gained = t
        elif not dealt:
            reset = t
        else:
            # a hit inside the gate: no gain, no reset; the losses so far stay booked on the reset time
            level += lost
    total = sum(held)
    return [x / total for x in held]


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--seconds", type=float, default=4e6)
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--json")
    a = ap.parse_args()
    rows, bad = [], 0
    for case in CASES:
        m, hits, gain, to_max, taken, when_hit, loss, delay, lose_all = case
        sim = simulate(*case, a.seconds, a.seed)
        model = rage.distribution(m, hits, gain, to_max, taken, when_hit, loss, delay, LOCKOUT, lose_all)
        diff = max(abs(x - y) for x, y in zip(sim, model))
        ok = diff <= TOLERANCE
        bad += not ok
        rows.append({**dict(zip(NAMES, case)), "simulated_average": round(sum(k * p for k, p in enumerate(sim)), 4),
                     "model_average": round(sum(k * p for k, p in enumerate(model)), 4), "largest_difference": round(diff, 5), "ok": ok})
        print(rows[-1], flush=True)
    out = {"seconds": a.seconds, "seed": a.seed, "lockout_s": LOCKOUT, "tolerance": TOLERANCE, "rows": rows, "failures": bad}
    if a.json:
        with open(a.json, "w", encoding="utf-8", newline="\n") as f:
            json.dump(out, f, indent=1)
            f.write("\n")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
