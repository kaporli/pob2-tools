"""What the standard mode (`evaluation/modes.py`, #388) changes in the coverage map, from its live record
(`scripts/check_second_options.py`, docs/evidence/STANDARD-MODE/units.json).

up    a unit that is partial only because its reader needs a second option is modeled when that option is in the mode and
      the record has the stat, so a score moved with it. A reason that names
      anything else as well (scored for n of m, a choice, a missing rule) keeps the unit partial, and so does a stat that moved nothing.
down  a skill that the mode never scores without a gap (`Score.not_covered`, `gap` in the record) is not covered: its modeled units are partial.
"""
from __future__ import annotations

import json
import re
from pathlib import Path

RECORD = Path(__file__).resolve().parents[1] / "docs" / "evidence" / "STANDARD-MODE" / "units.json"
MOVE_WHILE = "changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving"
# (the whole reason, the options or snapshots it asks for, the status and the reason once they are on)
GROUNDS = tuple((re.compile(text), needs, status, why) for text, needs, status, why in (
    (r"the shot also needs the links2 snapshots", ("open_skills", "links2"), "modeled", ""),
    (r"only with open_skills on", ("open_skills",), "modeled", ""),
    (r"read only when the main skill freezes or electrocutes the target \(it needs the elemental ailments snapshot\)", ("curse_warcry", "elemental"), "modeled", ""),
    (r"needs the elemental ailment snapshot or a declared rate of the ailment", ("held_buffs", "elemental"), "modeled", ""),
    (r"Mana is scored only in an opt-in model", ("mana",), "modeled", ""),
    (r"changes maximum Mana only, which is scored only in the opt-in mana model", ("mana", "hit_rules"), "modeled", ""),
    (r"a condition is derived only with the opt-in mana model( \(ClientScorer\(mana=True\)\))?: [^;]*", ("mana", "conditions", "uptime"), "modeled", ""),
    (r"both lines are read only with the opt-in defence stats, together", ("defence_stats", "keystones"), "modeled", ""),
    (r"read for damage over time, and only with defence_stats=True", ("defence_stats",), "modeled", ""),
))
GAP = "not covered yet: the standard mode scores this skill with a gap ({})"


def read():
    return json.loads(RECORD.read_text(encoding="utf-8"))


def options():
    """The options that are on and the snapshots that are given in the standard mode."""
    from pob2opt.evaluation import modes
    return {k for k, v in modes.OPTIONS.items() if v} | set(modes.HASHES)


def ground(reason, on):
    """(status, reason) of a unit whose only ground for partial is an option of the mode, else None."""
    return next(((status, why) for text, needs, status, why in GROUNDS if set(needs) <= on and text.fullmatch(reason)), None)


def apply(units, record=None, on=None):
    """Change the units in place. record: units.json. Returns {"up", "down"}: the changed units."""
    record = read() if record is None else record
    gaps = record["gap"]
    on, out = options() if on is None else on, {"up": [], "down": []}
    for u in units:
        if u["category"] == "skills" and u["entity"] in gaps:
            if u["status"] in ("modeled", "modeled_declared"):
                missing = dict.fromkeys(m for part in gaps[u["entity"]].values() for m in part)
                u.update(status="partial", reason=GAP.format("; ".join(missing)))
                out["down"].append(u)
            continue
        if u["status"] != "partial":
            continue
        got = ground(u["reason"], on)
        if got and u["reader"].startswith("movement model"):  # the player's route is declared, as for the skills the default scores
            got = ("modeled_declared", MOVE_WHILE)
        if got and u["stat"] in (record["skills"].get(u["entity"], ()) if u["category"] == "skills" else record["stats"]):
            u.update(status=got[0], reason=got[1])
            out["up"].append(u)
    return out
