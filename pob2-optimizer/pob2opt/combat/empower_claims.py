"""What the opt-in empowering skill model reads, for the coverage map (#329). Kept apart from `combat.empower`, which holds the rules.

A stat of an empowering skill is `modeled` when the build gives the share of Empowered uses, `modeled_declared` when that rests on a
declared state. A modifier of every warcry is `partial`: it moves the score only beside a warcry with a rule. The cap of
Barrage's cooldown and how long a buff waits for its Attack are read but not claimed: they change a score only at very slow use rates.
`scripts/check_empowering.py` changes each claimed number and checks that the dps moves.
"""
from __future__ import annotations

from . import empower as emp

READER = emp.READER
MODS = emp.MODS
MOD_WHY = "read for the warcries with a rule that Empower the main skill (Infernal Cry, Whispers of the Damned, Seismic Cry); the others are refused"


def _stats(rule):
    out = [rule.gain and rule.gain[0], rule.convert and rule.convert[0], rule.repeats, rule.repeats_less, rule.aftershocks,
           rule.added and rule.added[0], rule.combo, rule.count]
    if rule.count is None and not rule.sustained:
        out += [emp.PER_POWER, emp.POWER_CAP, emp.MINIMUM]
    return {s for s in out if s}


def modeled(snapshot):
    """{"skills": {skill: {stat: [status, reason]}}, "mods": {stat of a modifier or passive: [status, reason]}}."""
    skills = {}
    for skill, rule in emp.RULES.items():
        if skill not in snapshot["effects"]:
            continue
        keys = {s for p in snapshot["effects"][skill]["parts"] for t in ("constants", "implicit", "levels") for s in p[t]}
        got = ["modeled_declared", f"declared: {rule.state}"] if rule.state else [
            "modeled_declared", "the share of uses inside it is declared"] if rule.sustained else ["modeled", ""]
        skills[skill] = {s: got for s in sorted(_stats(rule) & keys)}
    return {"skills": skills, "mods": {s: ["partial", MOD_WHY] for s in MODS}}
