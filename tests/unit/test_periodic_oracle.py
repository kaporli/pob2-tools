"""Randomized cross-check of simulate() effect modes against an integer timestep oracle."""
import random

from pob2opt.combat.encounter import Action, Actor, Target, simulate

MODES = ("stack", "refresh", "overwrite")
SKILLS = ("alpha", "beta", "gamma")
EFFECT = "fx"
COUNT = 2000


def oracle(casts, mode, interval, limit):
    """Step t = 0..limit. Impacts first, then due ticks in scheduling order."""
    impacts = {}
    for at, skill, ticks, dmg in casts:
        impacts.setdefault(at + 1, []).append((skill, ticks, dmg))
    streams, out, ticket = [], [], 0
    for t in range(limit + 1):
        for skill, ticks, dmg in impacts.get(t, ()):
            new = {"next": t + interval, "left": ticks, "skill": skill,
                   "dmg": dmg, "tk": ticket}
            if mode == "stack":
                streams.append(new)
                ticket += 1
            elif mode == "overwrite":
                streams = [new]
                ticket += 1
            elif streams:
                streams[0]["left"] = ticks
            else:
                streams.append(new)
                ticket += 1
        due = sorted((s for s in streams if s["next"] == t), key=lambda s: s["tk"])
        for s in due:
            out.append((t, s["skill"], s["dmg"]))
            s["left"] -= 1
            if s["left"] > 0:
                s["next"] = t + interval
                s["tk"] = ticket
                ticket += 1
            else:
                streams.remove(s)
    return out


def test_tick_sequences_match_independent_time_steps():
    rng = random.Random(80)
    for i in range(COUNT):
        mode = MODES[i % 3]
        limit = rng.randint(4, 40)
        interval = rng.randint(1, 6)
        n = min(rng.randint(1, 7), limit)
        ats = sorted(rng.sample(range(limit), n))
        casts = [(at, rng.choice(SKILLS), rng.randint(1, 5), rng.randint(1, 9)) for at in ats]
        actions = [
            Action(at_us=at, skill=skill, target="t", damage=rng.randint(0, 5),
                   duration_us=1, delay_us=0, ticks=ticks, interval_us=interval,
                   tick_damage=dmg, effect_id=EFFECT, effect_mode=mode)
            for at, skill, ticks, dmg in casts
        ]
        res = simulate(Actor(mana=0), (Target("t", 10 ** 12),), tuple(actions), limit)
        got = [(r.time_us, r.skill, r.raw) for r in res.trace if r.kind == "tick"]
        want = oracle(casts, mode, interval, limit)
        assert got == want, (i, mode, interval, limit, casts)
