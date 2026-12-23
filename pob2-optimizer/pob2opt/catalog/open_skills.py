"""What the hit needs to take weapon bases and skills it used to refuse, read from the client (#391). See docs/specs/open-skills.md.

`display_only`: the implicit mods of weapon bases that have no stat, no granted effect and only the mod family
`DisplayOnlyCharacterSkill`. They print the skill a weapon class gives (Spear Throw, Parry) and change nothing else.
`skills`: the stat ids of every stat set of every gem effect, so a score can say which of them the hit does not read.
`lucky_rolls`: how often a lucky value is rolled, from the keyword text.
`values`: the values of the stats in `USE_STATS` per effect and stat set: what decides the time of a use, its hits and its needs.
`ammo`: {shot: ammunition skill}, the pairs of crossbow skills in one gem effect. `reload_ms`: the reload time of each crossbow base.
`free`: the effects whose cost list is empty on every level. An effect the client marks as unused is left out.
`forms`: {effect: shapeshift form}. `talisman_forms`: the forms that have a basic attack, which are those a Talisman gives.
`grenades`: the effects of the client type Grenade that are neither ammunition nor its shot: they are thrown with the crossbow.
`combos`: {effect: the stat set number of each step} of the skills whose steps use different stat sets. The number of steps is the number of
animations of the combo in the animation controller, and the client picks the stat set from the step (0x1c18430).
"""
from __future__ import annotations

import hashlib
import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.open_skills/4"
FAMILY = "DisplayOnlyCharacterSkill"
LUCKY_SHA256 = "0dd0aefb2fe61a04e16d1c7ce8ec6210f2d1de12c09b0271557af8a4975c6eb3"  # the keyword text that says a lucky value is the better of two rolls
AMMO, SHOT, GRENADE = "CrossbowAmmoSkill", "CrossbowSkill", "Grenade"
# The stats that name the additional stat set of a combo step, second to sixth, and of the last step (0 or absent: the primary set).
STEP_STATS = tuple(f"statset_index_for_{n}_animation_combo_index" for n in ("second", "third", "fourth", "fifth", "sixth"))
FINAL_STAT = "statset_index_for_final_animation_combo_index"
DURATION = "base_skill_effect_duration"  # kept for the skills of `PULSES` only: nothing here reads it of another
# Skills that place an object which hits again and again: {effect: (its interval, how many of them last at once)}. See docs/specs/open-skills.md.
PULSES = {"SolarOrbPlayer": ("solar_orb_base_pulse_frequency_ms", "solar_orb_base_maximum_number_of_orbs"),
          "BatwingBrumePlayer": ("batwing_brume_batstorm_hit_interval_ms", "batstorm_maximum_number_of_storms_allowed")}
# Skills that detonate after `FUSE`: {effect: (how many wait at once, None without a limit; the stat set that detonates, 1 for a skill whose first set
# is the detonation)}. The limit stats of the three: 0x2761f10, 0x27614b0, 0x27fbc60. See docs/specs/open-skills.md, "Delayed blasts".
FUSE = "base_skill_detonation_time"  # kept for every skill: `Score.gaps` reports it
FUSES = {"EarthquakePlayer": ("base_number_of_earthquakes_allowed", 2), "ExplosiveSpearPlayer": ("base_number_of_remote_spear_mines_allowed", 2),
         "PestilentVolleyPlayer": (None, 2), "FrostBombPlayer": ("base_maximum_number_of_frost_bombs", 1)}
FUSE_STATS = (FUSE, *(row[0] for row in FUSES.values() if row[0]))
# A skill that hits with both weapons in one use, and the factor on its damage with two weapons (0x26b47a0), kept for the skills of `FUSES` only.
BOTH_WEAPONS, DUAL_DAMAGE = "display_skill_hits_with_both_weapons_when_dual_wielding", "active_skill_damage_+%_final_while_dual_wielding"
# The animation controllers of the player: on foot, and in the form that has a combo of its own.
CONTROLLERS = {None: "metadata/characters/character.act", "Wolf": "metadata/monsters/werewolf/werewolfplayer.act"}
UNUSED = "[DNT"  # how the description of a skill that is not in the game starts
# Stats that decide how long one use takes, how often it hits or what it needs. `combat.open_skills` has a rule or a refusal for each.
USE_STATS = frozenset({
    "skill_minimum_use_time_ms", "skill_added_attack_time_by_distance_ms", "active_skill_base_attack_time_override",
    "bear_skills_additional_base_attack_time_when_performing_from_default_stance",
    "bear_skills_additional_base_attack_time_when_performing_from_standing_stance",
    "base_number_of_crossbow_bolts", "active_skill_reload_speed_+%_final", "active_skill_requires_X_frenzy_charges",
    "supplementary_stat_container_attack_speed_+%_final", *STEP_STATS, FINAL_STAT,
    *(s for row in PULSES.values() for s in row), DURATION, DUAL_DAMAGE, *FUSE_STATS})
_STATS = tuple(f"Stat{n}" for n in range(1, 9))
TABLES = (("Stats", ("Id",)), ("ModFamily", ("Id",)), ("Mods", ("Id", "Families", "GrantedEffectsPerLevel") + _STATS),
          ("BaseItemTypes", ("Id", "Implicit_Mods")), ("WeaponTypes", ("BaseItemType", "ReloadTime")), ("ModGrantedSkills", ("Mod",)),
          ("GemEffects", ("GrantedEffect", "AdditionalGrantedEffects")),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets", "ActiveSkill", "CostTypes", "Animation")), ("Animation", ("Id",)),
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
        kept = USE_STATS - (set() if effects[e]["Id"] in PULSES else {DURATION}) - (set() if effects[e]["Id"] in FUSES else {DUAL_DAMAGE})
        rows = {str(n): {k: v for k, v in found[s].items() if k in kept} for n, s in enumerate(own, 1) if kept & set(found.get(s, ()))}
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
            "grenades": sorted(effects[e]["Id"] for e in rows if GRENADE in types(e) and not types(e) & {AMMO, SHOT}),
            "reload_ms": {tables["BaseItemTypes"][w["BaseItemType"]]["Id"]: w["ReloadTime"] for w in tables["WeaponTypes"] if w["ReloadTime"]},
            "free": sorted(effects[e]["Id"] for e in rows if not effects[e]["CostTypes"] and e not in paid
                           and not (skills[effects[e]["ActiveSkill"]]["Description"] or "").startswith(UNUSED)),
            "forms": {effects[e]["Id"]: forms[f] for e in sorted(rows) if (f := skills[effects[e]["ActiveSkill"]]["ShapeShiftForm"]) is not None}}


def combo_lengths(text):
    """{animation: {depth of its block: {number of animations}}} of an animation controller. A combo is a chain of animations joined by `then`; a
    template counts for the animations of its own chain. Combos of a weapon pair are in a block inside that of the weapon."""
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    tokens = re.findall(r"[{};=]|[^\s{};=]+", re.sub(r"//[^\n]*", "", re.sub(r'"[^"]*"', '""', text)))
    chains, depth, i = {}, 0, 0
    while i < len(tokens):
        depth += {"{": 1, "}": -1}.get(tokens[i], 0)
        if tokens[i] == "=" and i and tokens[i - 1] not in "{};=":
            name, parts, more = tokens[i - 1], [], True
            while more and i + 1 < len(tokens):
                parts.append(tokens[i + 1])
                while i + 1 < len(tokens) and tokens[i] != ";":
                    i += 1
                more = tokens[i + 1:i + 2] == ["then"]
                i += more
            chains.setdefault(name, []).append((depth, parts))
        i += 1

    def length(parts, seen=()):
        total = 0
        for p in parts:
            inner = chains.get(p, ()) if p.startswith("Template::") and p not in seen else ()
            total += length(inner[-1][1], (*seen, p)) if inner else 1
        return total

    out = {}
    for name, found in chains.items():
        for at, parts in found:
            out.setdefault(name, {}).setdefault(at, set()).add(length(parts))
    return out


def combos(tables, controllers, values, forms):
    """{effect id: [stat set number of each step]}. controllers: {form: text}. values, forms: `use_values` and `use_facts`. The last step takes
    `FINAL_STAT`, step n of the others its own stat, and a skill has no stat set above its last one. A skill whose controller does not give one
    number of steps is left out, so it stays refused."""
    effects, names = tables["GrantedEffects"], [r["Id"] for r in tables["Animation"]]
    lengths = {form: combo_lengths(text) for form, text in controllers.items()}
    out = {}
    for e in _gem_effects(tables):
        own = values.get(effects[e]["Id"], {}).get("1", {})
        index = [own.get(s, {}).get("base", 0) for s in (*STEP_STATS, FINAL_STAT)]
        if not any(index):
            continue
        name, form = names[effects[e]["Animation"]], forms.get(effects[e]["Id"])
        found = lengths.get(form, {}).get(name)
        steps = found[min(found)] if found else ()
        if len(steps) != 1 or not 1 < min(steps) <= len(STEP_STATS) + 1:
            continue
        most = len(effects[e]["AdditionalStatSets"] or ())
        out[effects[e]["Id"]] = [1 + min(i, most) for i in (0, *index[:min(steps) - 2], index[-1])]
    return out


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


def project(tables, controllers):
    text = {r["Id"]: r["Definition"] for r in tables["KeywordPopups"]}.get("Lucky")
    if hashlib.sha256((text or "").encode("utf-8")).hexdigest() != LUCKY_SHA256:
        raise ValueError("the Lucky keyword is not the recorded wording")
    values, facts = use_values(tables), use_facts(tables)
    return {"display_only": display_only(tables), "lucky_rolls": 2, "skills": skill_sets(tables), "values": values, **facts,
            "combos": combos(tables, controllers, values, facts["forms"])}


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, tuple(CONTROLLERS.values()), TABLES)
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]}, **project(raw["tables"], {form: raw["contents"][path] or "" for form, path in CONTROLLERS.items()})}


def load(snapshot, digest):
    """Validate a snapshot against `digest`."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or any(not isinstance(snapshot.get(k), list) for k in ("display_only", "free", "talisman_forms", "grenades"))
            or any(not isinstance(snapshot.get(k), dict) for k in ("skills", "values", "ammo", "reload_ms", "forms", "combos"))
            or type(snapshot.get("lucky_rolls")) is not int or snapshot["lucky_rolls"] < 2):
        raise ValueError("invalid or stale open skills snapshot")
    return snapshot
