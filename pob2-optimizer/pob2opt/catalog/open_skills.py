"""What the hit needs to take weapon bases and skills it used to refuse, read from the client (#391). See docs/specs/open-skills.md.

`display_only`: the implicit mods of weapon bases that have no stat, no granted effect and only the mod family
`DisplayOnlyCharacterSkill`. They print the skill a weapon class gives (Spear Throw, Parry) and change nothing else.
`skills`: the stat ids of every stat set of every gem effect, so a score can say which of them the hit does not read.
`lucky_rolls`: how often a lucky value is rolled, from the keyword text.
`values`: the values of the stats in `USE_STATS` per effect and stat set: what decides the time of a use, its hits and its needs.
`ammo`: {shot: ammunition skill}, the pairs of crossbow skills in one gem effect. `reload_ms`: the reload time of each crossbow base.
`free`: the effects whose cost list is empty on every level. An effect the client marks as unused is left out.
`forms`: {effect: shapeshift form}. `talisman_forms`: the forms that have a basic attack, which are those a Talisman gives.
"""
from __future__ import annotations

import hashlib

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.open_skills/2"
FAMILY = "DisplayOnlyCharacterSkill"
LUCKY_SHA256 = "0dd0aefb2fe61a04e16d1c7ce8ec6210f2d1de12c09b0271557af8a4975c6eb3"  # the keyword text that says a lucky value is the better of two rolls
AMMO, SHOT = "CrossbowAmmoSkill", "CrossbowSkill"
UNUSED = "[DNT"  # how the description of a skill that is not in the game starts
# Stats that decide how long one use takes, how often it hits or what it needs. `combat.open_skills` has a rule or a refusal for each.
USE_STATS = frozenset({
    "skill_minimum_use_time_ms", "skill_added_attack_time_by_distance_ms", "active_skill_base_attack_time_override",
    "bear_skills_additional_base_attack_time_when_performing_from_default_stance",
    "bear_skills_additional_base_attack_time_when_performing_from_standing_stance",
    "base_number_of_crossbow_bolts", "active_skill_reload_speed_+%_final", "active_skill_requires_X_frenzy_charges",
    "wyvern_devour_near_target_attack_speed_+%_final", "wyvern_devour_far_target_attack_speed_+%_final"})
_STATS = tuple(f"Stat{n}" for n in range(1, 9))
TABLES = (("Stats", ("Id",)), ("ModFamily", ("Id",)), ("Mods", ("Id", "Families", "GrantedEffectsPerLevel") + _STATS),
          ("BaseItemTypes", ("Id", "Implicit_Mods")), ("WeaponTypes", ("BaseItemType", "ReloadTime")), ("ModGrantedSkills", ("Mod",)),
          ("GemEffects", ("GrantedEffect", "AdditionalGrantedEffects")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill", "CostTypes")),
          ("ActiveSkills", ("ActiveSkillTypes", "ShapeShiftForm", "Description")), ("ActiveSkillType", ("Id",)), ("ShapeShiftForms", ("Id",)), ("CharacterShapeShiftBasicSkills", ("ShapeShiftForm",)),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "CostAmounts")),
          ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues", "IgnoredStats")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "AdditionalStats", "AdditionalStatsValues", "AdditionalFlags")),
          ("KeywordPopups", ("Id", "Definition")))


def display_only(tables):
    """Ids of the display-only weapon implicits. A mod without stats that is not of the family is an error, not a display mod."""
    mods, families = tables["Mods"], tables["ModFamily"]
    granting = {r["Mod"] for r in tables["ModGrantedSkills"]}
    rows = {m for w in tables["WeaponTypes"] for m in tables["BaseItemTypes"][w["BaseItemType"]]["Implicit_Mods"] or ()}
    out = []
    for i in sorted(rows):
        mod = mods[i]
        if any(mod[s] is not None for s in _STATS):
            continue
        if [families[f]["Id"] for f in mod["Families"] or ()] != [FAMILY] or mod["GrantedEffectsPerLevel"] or i in granting:
            raise ValueError(f"weapon implicit {mod['Id']} has no stat and is not display only")
        out.append(mod["Id"])
    return sorted(out)


def _gem_effects(tables):
    """The rows of the non-support effects of the gem rows."""
    rows = {e for g in tables["GemEffects"] for e in [g["GrantedEffect"], *(g["AdditionalGrantedEffects"] or ())] if e is not None}
    return sorted(e for e in rows if not tables["GrantedEffects"][e]["IsSupport"])


def use_values(tables):
    """{effect id: {stat set number: {stat: {"base": the constant, "levels": {gem level: what the level adds}}}}} of `USE_STATS`."""
    names = [s["Id"] for s in tables["Stats"]]
    sets, effects = tables["GrantedEffectStatSets"], tables["GrantedEffects"]
    found = {}

    def entry(row, stat):
        return found.setdefault(row, {}).setdefault(names[stat], {"base": 0, "levels": {}})

    for i, r in enumerate(sets):
        for s, v in zip(r["ConstantStats"] or (), r["ConstantStatsValues"] or ()):
            if names[s] in USE_STATS:
                entry(i, s)["base"] += v
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        for s, v in zip(r["AdditionalStats"] or (), r["AdditionalStatsValues"] or ()):
            if names[s] in USE_STATS:
                levels, key = entry(r["StatSet"], s)["levels"], str(r["GemLevel"])
                levels[key] = levels.get(key, 0) + v
    out = {}
    for e in _gem_effects(tables):
        own = [effects[e]["StatSet"], *(effects[e]["AdditionalStatSets"] or ())]
        rows = {str(n): found[s] for n, s in enumerate(own, 1) if s in found}
        if rows:
            out[effects[e]["Id"]] = rows
    return out


def use_facts(tables):
    """{"ammo", "reload_ms", "free", "forms", "talisman_forms"}: see the module docstring."""
    effects, skills = tables["GrantedEffects"], tables["ActiveSkills"]
    kinds = [r["Id"] for r in tables["ActiveSkillType"]]
    forms = [r["Id"] for r in tables["ShapeShiftForms"]]
    rows = set(_gem_effects(tables))

    def types(e):
        return {kinds[t] for t in skills[effects[e]["ActiveSkill"]]["ActiveSkillTypes"] or ()}

    ammo = {}
    for g in tables["GemEffects"]:
        own = [e for e in [g["GrantedEffect"], *(g["AdditionalGrantedEffects"] or ())] if e in rows]
        loads, shots = [e for e in own if AMMO in types(e)], [e for e in own if SHOT in types(e) and AMMO not in types(e)]
        if loads and shots:
            if len(loads) > 1 or any(ammo.setdefault(effects[s]["Id"], effects[loads[0]]["Id"]) != effects[loads[0]]["Id"] for s in shots):
                raise ValueError(f"{effects[shots[0]]['Id']}: more than one ammunition skill")
    paid = {r["GrantedEffect"] for r in tables["GrantedEffectsPerLevel"] if r["CostAmounts"]}
    return {"talisman_forms": sorted(forms[r["ShapeShiftForm"]] for r in tables["CharacterShapeShiftBasicSkills"]),
            "ammo": dict(sorted(ammo.items())),
            "reload_ms": {tables["BaseItemTypes"][w["BaseItemType"]]["Id"]: w["ReloadTime"] for w in tables["WeaponTypes"] if w["ReloadTime"]},
            "free": sorted(effects[e]["Id"] for e in rows if not effects[e]["CostTypes"] and e not in paid
                           and not (skills[effects[e]["ActiveSkill"]]["Description"] or "").startswith(UNUSED)),
            "forms": {effects[e]["Id"]: forms[f] for e in sorted(rows) if (f := skills[effects[e]["ActiveSkill"]]["ShapeShiftForm"]) is not None}}


def skill_sets(tables):
    """{effect id: [[stat set id, [stat ids], [ignored stat ids]], ...]} of every non-support gem effect, primary set first. A later set
    has the stats of the primary set without its ignored ones, and its own."""
    names = [s["Id"] for s in tables["Stats"]]
    sets, effects = tables["GrantedEffectStatSets"], tables["GrantedEffects"]
    stats = {i: set(r["ImplicitStats"] or ()) | set(r["ConstantStats"] or ()) for i, r in enumerate(sets)}
    for r in tables["GrantedEffectStatSetsPerLevel"]:
        stats[r["StatSet"]] |= set(r["FloatStats"] or ()) | set(r["AdditionalStats"] or ()) | set(r["AdditionalFlags"] or ())
    return {effects[e]["Id"]: [[sets[s]["Id"], sorted(names[i] for i in stats[s]), sorted(names[i] for i in sets[s]["IgnoredStats"] or ())]
                               for s in [effects[e]["StatSet"], *(effects[e]["AdditionalStatSets"] or ())] if s is not None]
            for e in _gem_effects(tables)}


def project(tables):
    text = {r["Id"]: r["Definition"] for r in tables["KeywordPopups"]}.get("Lucky")
    if hashlib.sha256((text or "").encode("utf-8")).hexdigest() != LUCKY_SHA256:
        raise ValueError("the Lucky keyword is not the recorded wording")
    return {"display_only": display_only(tables), "lucky_rolls": 2, "skills": skill_sets(tables), "values": use_values(tables), **use_facts(tables)}


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]}, **project(raw["tables"])}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or any(not isinstance(snapshot.get(k), list) for k in ("display_only", "free", "talisman_forms"))
            or any(not isinstance(snapshot.get(k), dict) for k in ("skills", "values", "ammo", "reload_ms", "forms"))
            or type(snapshot.get("lucky_rolls")) is not int or snapshot["lucky_rolls"] < 2):
        raise ValueError("invalid or stale open skills snapshot")
    return snapshot
