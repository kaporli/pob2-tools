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


def _shield(scorer, items):
    """The armour base worn in the off hand, None without one."""
    worn = next((i for i in items if i.get("slot") == "Weapon 2"), None)
    return None if worn is None or scorer.armour is None else armour_bases.find(scorer.armour, worn["base_id"])


def own_range(scorer, skill, part, level):
    """The range of the main hand an attack states itself ((type, low, high), ...), () for none, for a spell and outside the standard mode."""
    needs = _needs(scorer)
    if _row(scorer, skill) is None:
        return ()
    types = needs.own(skill, part).get("ranges", {}).get("main", {})
    return needs.range(types, level) if types else ()


def check_row(scorer, skill, items, stats=frozenset()):
    """Raise when neither hand holds a class the requirement row of a triggered skill lists, whatever its damage comes from (an amount, an Ignite). In every mode.
    stats: what the build's items and passives state."""
    allowed = {c["class_id"] for c in (scorer.replay._reqs.get((skill,)) or {"allowed": ()})["allowed"]}
    worn, shield = {i["slot"]: i["base_id"] for i in items if i.get("slot") in ("Weapon 1", "Weapon 2")}, _shield(scorer, items)
    held = {scorer.replay.weapon_class(b) for b in worn.values()} | ({shield["item_class"]} if shield else set()) | (set() if "Weapon 1" in worn else {weapon_needs.UNARMED})
    if allowed and not allowed & held:
        main = scorer.replay.weapon_class(worn["Weapon 1"]) if "Weapon 1" in worn else weapon_needs.UNARMED
        if lifted := weapon_needs.lifted(stats, scorer.replay.skill_tags(skill), allowed, main):
            raise ValueError(lifted)
        raise ValueError(f"incompatible weapon class: the skill needs {' or '.join(sorted(allowed))}")


def with_shield(scorer, request, totals):
    """The hit request with the worn shield's class and own Armour and Evasion, for a skill whose requirement row names shields. totals: () -> the defences of the build."""
    row = _row(scorer, request.skill)
    base = None if row is None or not weapon_needs.SHIELDS & {c["class_id"] for c in row["allowed"]} else _shield(scorer, request.items)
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
        kind = weapon_needs.NAMED.get(build.skill)
        if kind and kind != scorer.replay.worn_hands(build.items).main:
            assumed = f"its text names a {kind}; that it can be used without one is assumed, the client data asks for none"
            note, errs = f"{note}; {assumed}" if note else assumed, refusals.UNKNOWN
    return {**gaps, "not_covered": refusals.with_open(gaps.get("not_covered"), note, errs)} if note else gaps
