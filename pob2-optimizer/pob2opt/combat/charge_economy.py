"""Which charge and Rage stats the opt-in uptime score consumes (#363), for the coverage map (scripts/coverage_map.py).

`ClientScorer.score_uptime` (with a `catalog.charge_sources` snapshot) reads these stats from the nodes, the worn mods, the soul cores and
the supports' constant and implicit stats, and turns them into charge and Rage counts (`combat.uptime.charge_state`, `combat.rage.state`).
Charges have no inherent effect (KeywordPopups `Charges`: "They do not grant any inherent benefits"), so a charge stat changes the score
through the rows that read the count ("per Frenzy Charge", "while at maximum Power Charges", "if you've consumed a Frenzy Charge
Recently") and through a skill that consumes them. Rage has its own effect (more Attack damage per Rage).

modeled: the stat is read for every build whose skill or rows it applies to: maxima, durations, additional charge chances, periodic
gains, generators on the skill's hits and crits and on hits taken (the enemy profile), cannot gain, the supports' cannot generate, and the Rage stats of `combat.rage.claims`.
partial: read only in a case, with the reason; a generator on kill (the random-type one too) needs a kill rate.
"""
from __future__ import annotations

from ..catalog import charge_sources as cs
from . import rage

READER = "combat/uptime.py (opt-in charge uptime, score_uptime)"
BUILD_TRIGGERS = ("hit", "crit", "hit_taken")
CASE = {"melee_crit": "read only for a Melee skill", "bow_crit": "read only for a Bow skill",
        "kill": "needs a declared kill rate (Scenario.kill_rate) or derive_kills"}
_DECLARED = "the event rate is a declared scenario input (Scenario.events): no build model gives it"
_PARRIED = "the share of hits on a Parried enemy is assumed 1 unless declared (Scenario.parried_uptime)"
_CONSUME = ("read only for a skill that consumes charges (Build.charges, the consume chain; only Power Charge strikes are "
            "modelled)")


def claims():
    """{stat id: reader}: the stats score_uptime consumes for every build they apply to."""
    out = {}
    for stat in (*cs.MAXIMA.values(), *cs.DURATION, *cs.MORE, *cs.PERIODIC, *cs.CANNOT_GAIN, *cs.NO_GENERATE):
        out[stat] = READER
    out.update({s: READER for s, (_, trigger, _) in cs.GENERATORS.items() if trigger in BUILD_TRIGGERS})
    out.update(rage.claims())
    return out


def partial_claims():
    """{stat id: (reader, reason)}: the stats read only in a case."""
    out = {}
    for s, (_, trigger, _) in cs.GENERATORS.items():
        if trigger not in BUILD_TRIGGERS:
            out[s] = (READER, CASE.get(trigger) or (_PARRIED if trigger == "consume_parried" else _DECLARED))
    out.update({s: (READER, CASE[trigger]) for s, (trigger, _) in cs.RANDOM.items()})
    out.update({s: (READER, _PARRIED) for s in cs.ENABLERS})
    out.update({s: (READER, _CONSUME) for s in (*cs.SKIP, *cs.CANNOT_CONSUME)})
    out.update(rage.partial_claims())
    return out
