"""What the standard mode (`evaluation/modes.py`, #388) changes in the coverage map, from its live record
(`scripts/check_second_options.py`, docs/evidence/STANDARD-MODE/units.json).

up      a unit that is partial only because its reader needs a second option is modeled when that option is in the mode and
        the record has the stat, so a score moved with it. A reason that names
        anything else as well (scored for n of m, a choice, a missing rule) keeps the unit partial. So does a stat that moved nothing: then that is its reason.
down    a unit of a skill is partial when the mode has no clean number for it, with any build of the bench:
        gap      the skill scores, but every stat set that does has a gap (`Score.not_covered`): all its units
        refused  the mode refuses every stat set: the units whose reader needs its hit (`ON_HIT`). The other readers (a buff, a curse, a trigger, a minion) do not
        part     another stat set has a clean number: only the stats that no such set holds, of the same readers
radius  the second and third area radius count only where they move a score: as declared when the caller has to ask for that area. The length of a cone the
        engine takes for a circle is partial (`combat.hit_kind.CONES`).
"""
from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RECORD = ROOT / "docs" / "evidence" / "STANDARD-MODE" / "units.json"
CENSUS = ROOT / "docs" / "evidence" / "OPEN-SKILLS" / "census.json"
MOVE_WHILE = "changes the score only when the scenario declares a distance to cover during the fight and the skill can be used while moving"
ON_BLOCK = r"read; needs a hit that can be blocked: a source in the enemy profile, or score_block with this model on \(a second opt-in\)"
ALWAYS_HIT = r"read by the block score for the scored part; the default scores 13 of 33 gem skill parts that have it and refuses the rest"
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
    (ON_BLOCK, ("sustain", "block"), "modeled", ""),
    (ALWAYS_HIT, ("open_skills", "hit_rules", "block"), "modeled", ""),
))
# The readers that need a hit of the skill itself, by the start of their name. "Withered stacks of the aura" need none.
ON_HIT = ("skill geometry", "skill damage levels", "skill conversions", "skill charges", "combat/open_skills.py", "delayed blasts", "crowd control rules", "elemental ailment model",
          "combat/damage_matrix.py", "damage over time rules", "movement model", "kind of the hit")
DOT, AURA = "damage over time rules", "Withered stacks of the aura"
RADII = {"active_skill_base_secondary_area_of_effect_radius": "secondary", "active_skill_base_tertiary_area_of_effect_radius": "tertiary"}
GAP = "not covered yet: the standard mode scores this skill with a gap ({})"
REFUSED = "not covered yet: the standard mode gives this skill no number ({})"
PART = "not covered yet: only stat sets without a settled number have this stat ({})"
NO_MOVE = "read; no run of scripts/check_second_options.py shows that a score of the standard mode moves with it on every plain build it matters to"
UNTRIED = "no stat set of it was scored"
RADIUS = "changes the score only when the scenario declares that it hits with the {} area (radius)"
NO_RADIUS = "not covered yet: the {} area of the skill moves no score ({})"
COUNTED = ("modeled", "modeled_declared")


def read():
    """The record. An edit by hand no longer fits its digest."""
    from pob2opt.domain.identity import content_hash
    record = json.loads(RECORD.read_text(encoding="utf-8"))
    if content_hash({k: v for k, v in record.items() if k != "digest"}) != record.get("digest"):
        raise ValueError(f"{RECORD.name} is not what scripts/check_second_options.py wrote: run it again with --json")
    return record


def options():
    """The options that are on and the snapshots that are given in the standard mode."""
    from pob2opt.evaluation import modes
    return {k for k, v in modes.OPTIONS.items() if v} | set(modes.HASHES)


def ground(reason, on):
    """(status, reason) of a unit whose only ground for partial is an option of the mode, else None."""
    return next(((status, why) for text, needs, status, why in GROUNDS if set(needs) <= on and text.fullmatch(reason)), None)


def tried(record):
    """The skills the bench scored."""
    return set(json.loads(CENSUS.read_text(encoding="utf-8"))["skills"]) | set(record["also"])


class Skills:
    """What the record says of the skills."""
    def __init__(self, record, known):
        self.gap, self.part, self.radii, self.dots, self.known = record["gap"], record["part"], record["radii"], set(record["dots"]), known
        self.refused = {skill: why for why, skills in record["refused"].items() for skill in skills}

    def uncovered(self, u):
        """Why a unit of a skill has no clean number behind it, else None."""
        skill, reader = u["entity"], u["reader"]
        if skill in self.gap:
            return GAP.format("; ".join(self.gap[skill]))
        if not reader.startswith(ON_HIT) or AURA in reader:
            return None
        why = self.refused.get(skill) or (None if skill in self.known else UNTRIED)
        if why:  # `score_dot` adds the skill's own damage over time to another skill's when the caller lists it
            return None if u["status"] == "modeled_declared" and reader.startswith(DOT) and skill in self.dots else REFUSED.format(why)
        part = self.part.get(skill)
        return PART.format("; ".join(part["why"])) if part and u["stat"] in part["stats"] else None

    def radius(self, u):
        """(status, reason) of a second or third area radius that a hit reads and of the length of a cone, None for every other unit."""
        from pob2opt.catalog import skill_geometry
        from pob2opt.combat import hit_kind
        if u["stat"] == skill_geometry.RADIUS and any(u["entity"] == skill for skill, _ in hit_kind.CONES):
            return "partial", hit_kind.CONE
        if u["stat"] not in RADII or not u["reader"].startswith(ON_HIT):
            return None
        name, how = RADII[u["stat"]], self.radii.get(u["entity"], {}).get(u["stat"], "no scored build")
        if how == "undeclared":
            return None
        return ("modeled_declared", RADIUS.format(name)) if how == "declared" else ("partial", NO_RADIUS.format(name, how))


def apply(units, record=None, on=None, known=None):
    """Change the units in place. record: units.json. known: the skills it tried. Returns {"up", "down", "declared"}: the changed units."""
    record = read() if record is None else record
    on, out = options() if on is None else on, {"up": [], "down": [], "declared": []}
    skills = Skills(record, tried(record) if known is None else known)
    for u in units:
        skill, was = u["category"] == "skills", u["status"]
        if was not in (*COUNTED, "partial"):
            continue
        got = ground(u["reason"], on) if was == "partial" else None
        new = skills.uncovered(u) if skill else None
        if new:
            if was != "partial":
                out["down"].append(u)
            if was != "partial" or got:
                u.update(status="partial", reason=new)
            continue
        if got and u["reader"].startswith("movement model"):  # the player's route is declared, as for the skills the default scores
            got = ("modeled_declared", MOVE_WHILE)
        if got and u["stat"] in (record["skills"].get(u["entity"], ()) if skill else record["stats"]):
            u.update(status=got[0], reason=got[1])
        elif got:  # the option is on, so it is no longer the reason
            u["reason"] = NO_MOVE
        radius = skills.radius(u) if skill and u["status"] in COUNTED else None
        if radius:
            u.update(status=radius[0], reason=radius[1])
        if u["status"] != was:
            out["up" if was == "partial" else "declared" if u["status"] in COUNTED else "down"].append(u)
    return out
