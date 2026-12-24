"""What the score adds for attacks that hit with an empty hand, a shield or a range of their own (#391, standard mode): the defences of the worn shield,
and what the number of such an attack leaves out. The rules are in `combat.weapon_needs`. See docs/specs/weapon-needs.md."""
from __future__ import annotations

from dataclasses import replace

from ..catalog import armour_bases
from ..combat import weapon_needs
from . import refusals


def _needs(scorer):
    return None if scorer.open_skills is None else scorer.open_skills.hands


def _row(scorer, skill):
    """The requirement row of a skill the rules of `weapon_needs` hold for, else None."""
    row = scorer.replay._reqs.get((skill,))
    return row if row is not None and _needs(scorer) is not None and scorer.open_skills.by_hand(skill, row, scorer.replay.skill_tags(skill)) else None


def own_range(scorer, skill, part, level):
    """The range of the main hand an attack states itself ((type, low, high), ...), () for none, for a spell and outside the standard mode."""
    needs = _needs(scorer)
    if _row(scorer, skill) is None:
        return ()
    types = needs.own(skill, part).get("ranges", {}).get("main", {})
    return needs.range(types, level) if types else ()


def with_shield(scorer, request, totals):
    """The hit request with the worn shield's class and own Armour and Evasion, for a skill whose requirement row names shields. totals: () -> the defences of the build."""
    worn, row = next((i for i in request.items if i.get("slot") == "Weapon 2"), None), _row(scorer, request.skill)
    base = None if worn is None or row is None or not weapon_needs.SHIELDS & {c["class_id"] for c in row["allowed"]} else armour_bases.find(scorer.armour, worn["base_id"])
    if base is None:
        return request
    return replace(request, shield={**totals()["items"]["Weapon 2"], "class": base["item_class"]})


def report(scorer, build, gaps):
    """`Score.gaps` with what a use of the skill leaves out (`weapon_needs.OPEN`), or the assumption its base damage rests on (`ASSUMED`)."""
    if gaps is None or _needs(scorer) is None:
        return gaps
    note, errs = weapon_needs.ASSUMED.get(build.skill), refusals.UNKNOWN
    if build.triggered_us is None and build.part == 1:
        note, errs = weapon_needs.OPEN.get(build.skill, (note, errs))
    return {**gaps, "not_covered": refusals.with_open(gaps.get("not_covered"), note, errs)} if note else gaps
