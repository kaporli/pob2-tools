"""What the opt-in empowering skill model reads, for the coverage map (#329). Kept apart from `combat.empower`, which holds the rules.

A stat of an empowering skill is `modeled` when the build gives the share of Empowered uses, `modeled_declared` when that share is declared. The
modifiers it shares with the warcries are claimed by `combat.warcries`. The cap of Barrage's cooldown and how long the Empowerment lasts are
read but not claimed: they change a score only at very slow use rates.
`scripts/check_empowering.py` changes each claimed number and checks that the dps moves.
"""
from __future__ import annotations

from . import empower as emp

READER = emp.READER


def _stats(rule):
    return {s for s in (rule.gain and rule.gain[0], rule.convert and rule.convert[0], rule.repeats, rule.repeats_less, rule.added and rule.added[0],
                        rule.combo, rule.count) if s}


def modeled(snapshot):
    """{"skills": {skill: {stat: [status, reason]}}}."""
    skills = {}
    for skill, rule in emp.RULES.items():
        if skill not in snapshot["effects"]:
            continue
        keys = {s for p in snapshot["effects"][skill]["parts"] for t in ("constants", "implicit", "levels") for s in p[t]}
        got = ["modeled_declared", "the share of uses inside it is declared"] if rule.sustained else ["modeled", ""]
        skills[skill] = {s: got for s in sorted(_stats(rule) & keys)}
    return {"skills": skills}
