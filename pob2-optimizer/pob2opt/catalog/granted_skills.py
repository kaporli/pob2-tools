"""Skills granted by nodes, items and gems: who grants what, the player level each gem level needs, base values per level (#313).

What the client holds, and where:
* a passive node grants a gem: `PassiveSkills.GrantedSkill` (a `SkillGems` row);
* an item modifier grants a gem: `ModGrantedSkills` and `CharacterSkillDisplayMods`; a base item: `ItemInherentSkills`;
* a gem lists its effects: `GemEffects.GrantedEffect` and `AdditionalGrantedEffects` (a Herald carries its explosion skill
  there). Supports are gem effects too, and none of them lists a granted skill: no support grants a skill;
* the player level each gem level needs: `ItemExperiencePerLevel` for the gem's `ItemExperienceType`;
* base values per level: `GrantedEffectStatSetsPerLevel` (float stats with `BaseResolvedValues`, additional stats, base
  multiplier, base critical chance) and the constants of `GrantedEffectStatSets`.
What the client does not hold: the level of a skill an item grants. `ModGrantedSkills` has no level column, the stat text of such a
modifier has no placeholder for one (the item line "Grants Skill: Level 19 ..." is built outside the tables read here), and the
required level of the base item does not give it. The level an item states is therefore an input (`combat.granted.level_of`).
See docs/specs/granted-skill-level.md.
"""
from __future__ import annotations

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.granted_skills/1"
PINNED_HASH = "8d2a588972c735fd23aa34a5bf6e5c4f41b8f1477dcf0604d7970098630bfe27"  # Steam build 27491293
# Support stats that raise the level of the skill they support, and the skill type the supported skill must have ("" = any).
SUPPORT_LEVEL = {
    "supported_active_skill_gem_level_+": (), "supported_chaos_skill_gem_level_+": ("Chaos",),
    "supported_fire_skill_gem_level_+": ("Fire",), "supported_cold_skill_gem_level_+": ("Cold",),
    "supported_lightning_skill_gem_level_+": ("Lightning",), "supported_physical_skill_gem_level_+": ("Physical",),
    "supported_elemental_skill_gem_level_+": ("Fire", "Cold", "Lightning"), "supported_aura_skill_gem_level_+": ("Aura",),
    "supported_curse_skill_gem_level_+": ("AppliesCurse",), "supported_minion_skill_gem_level_+": ("Minion",),
    "supported_strike_skill_gem_level_+": ("Strike",),
}
# Item and node stats that raise the level of every skill of a type. Engine vocabulary read off the stat id and checked to exist
# in the client's Stats table. A tuple lists alternative types: the skill needs one of them. () is every skill.
GLOBAL_LEVEL = {
    "all_skill_gem_level_+": (), "attack_skill_gem_level_+": ("Attack",), "spell_skill_gem_level_+": ("Spell",),
    "melee_skill_gem_level_+": ("Melee",), "projectile_skill_gem_level_+": ("Projectile",),
    "fire_skill_gem_level_+": ("Fire",), "cold_skill_gem_level_+": ("Cold",), "lightning_skill_gem_level_+": ("Lightning",),
    "chaos_skill_gem_level_+": ("Chaos",), "physical_skill_gem_level_+": ("Physical",),
    "elemental_skill_gem_level_+": ("Fire", "Cold", "Lightning"), "minion_skill_gem_level_+": ("Minion",),
    "aura_skill_gem_level_+": ("Aura",), "curse_skill_gem_level_+": ("AppliesCurse",), "herald_skill_gem_level_+": ("Herald",),
    "strike_skill_gem_level_+": ("Strike",), "slam_skill_gem_level_+": ("Slam",), "nova_skill_gem_level_+": ("Nova",),
    "storm_skill_gem_level_+": ("Storm",), "totem_skill_gem_level_+": ("SummonsTotem",), "trap_skill_gem_level_+": ("Trapped",),
    "warcry_skill_gem_level_+": ("Warcry",), "mark_skill_gem_level_+": ("Mark",), "hazard_skill_gem_level_+": ("Hazard",),
    "grenade_skill_gem_level_+": ("Grenade",), "bow_skill_gem_level_+": ("Bow",), "crossbow_skill_gem_level_+": ("Crossbow",),
    "sword_skill_gem_level_+": ("Sword",),
}
TABLES = (
    ("Stats", ("Id",)),
    ("ActiveSkillType", ("Id",)), ("ActiveSkills", ("Id", "ActiveSkillTypes")),
    ("GrantedEffects", ("Id", "IsSupport", "ActiveSkill", "StatSet", "AdditionalStatSets")),
    ("GrantedEffectsPerLevel", ("GrantedEffect", "Level")),
    ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues")),
    ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "SpellCritChance", "AttackCritChance", "FloatStats",
                                       "BaseResolvedValues", "AdditionalStats", "AdditionalStatsValues", "BaseMultiplier")),
    ("GemEffects", ("Id", "GrantedEffect", "AdditionalGrantedEffects")),
    ("SkillGems", ("BaseItemType", "GemEffects", "ItemExperienceType", "Tier")),
    ("ItemExperiencePerLevel", ("ItemExperienceType", "ItemCurrentLevel", "Level")),
    ("PassiveSkills", ("Id", "PassiveSkillGraphId", "GrantedSkill")),
    ("Mods", ("Id", "Stat1", "Stat2", "Stat3", "Stat4", "Stat5", "Stat6", "Stat7", "Stat8")),
    ("BaseItemTypes", ("Id",)),
    ("ModGrantedSkills", ("Mod", "Skill")), ("CharacterSkillDisplayMods", ("Mod", "SkillGem")),
    ("ItemInherentSkills", ("BaseItemType", "SkillsGranted")),
)


def _int(v, what, lo=0, hi=None):
    if type(v) is not int or v < lo or (hi is not None and v >= hi):
        raise ValueError(f"{what}: invalid value {v!r}")
    return v


def _rows(tables, name):
    if not isinstance(tables, dict) or not isinstance(tables.get(name), list):
        raise ValueError(f"tables: missing {name}")
    return tables[name]


def requirements(rows):
    """{experience type: {gem level: player level}}. A requirement never falls as the level rises (a running maximum), and the
    last one holds for the levels after the table ends (see `required`)."""
    by = {}
    for i, r in enumerate(rows):
        t = _int(r["ItemExperienceType"], f"ItemExperiencePerLevel[{i}].ItemExperienceType")
        by.setdefault(t, {})[_int(r["ItemCurrentLevel"], f"ItemExperiencePerLevel[{i}].ItemCurrentLevel", 1)] = _int(
            r["Level"], f"ItemExperiencePerLevel[{i}].Level")
    out = {}
    for t, levels in by.items():
        floor, row = 0, {}
        for level in sorted(levels):
            floor = max(floor, levels[level])
            row[str(level)] = floor
        out[str(t)] = row
    return out


def required(snapshot, effect_id, level):
    """Player level a gem level of an effect needs: the table row of its experience type, the last row's value beyond the table.
    None when the effect has no experience type (no gem row)."""
    entry = snapshot["effects"][effect_id]
    if entry["exp_type"] is None:
        return None
    row = snapshot["requirements"][str(entry["exp_type"])]
    return row.get(str(level), row[max(row, key=int)] if row else None)


def natural_max(snapshot, effect_id):
    """Highest gem level the gem reaches by levelling: the rows of its experience type. Refused for an effect with no gem row."""
    entry = snapshot["effects"][effect_id]
    if entry["exp_type"] is None:
        raise ValueError(f"{effect_id}: no experience type (not a gem effect)")
    return max(int(k) for k in snapshot["requirements"][str(entry["exp_type"])])


def _stat_set_levels(tables, ids):
    sets = _rows(tables, "GrantedEffectStatSets")
    out = {}
    for i, r in enumerate(_rows(tables, "GrantedEffectStatSetsPerLevel")):
        w = f"GrantedEffectStatSetsPerLevel[{i}]"
        key = _int(r["StatSet"], w + ".StatSet", 0, len(sets)), _int(r["GemLevel"], w + ".GemLevel", 1)
        if key in out:
            raise ValueError(f"{w}: duplicate stat level {key}")
        refs, vals = r["FloatStats"], r["BaseResolvedValues"]
        if len(refs) != len(vals):
            raise ValueError(f"{w}: FloatStats/BaseResolvedValues unpaired")
        add, addv = r["AdditionalStats"], r["AdditionalStatsValues"]
        if len(add) != len(addv):
            raise ValueError(f"{w}: AdditionalStats/AdditionalStatsValues unpaired")
        out[key] = {"float": {ids[_int(s, w, 0, len(ids))]: _int(v, w, -2**31) for s, v in zip(refs, vals)},
                    "additional": {ids[_int(s, w, 0, len(ids))]: _int(v, w, -2**31) for s, v in zip(add, addv)},
                    "base_multiplier": _int(r["BaseMultiplier"], w + ".BaseMultiplier", -10**9),
                    "spell_crit": _int(r["SpellCritChance"], w + ".SpellCritChance", -10**9),
                    "attack_crit": _int(r["AttackCritChance"], w + ".AttackCritChance", -10**9)}
    return out


def build(tables):
    """The snapshot body from the client tables (pure; `capture` reads them). Only effects some node, item, base item or gem
    grants appear, plus the supports (for their level stats)."""
    ids = [r["Id"] for r in _rows(tables, "Stats")]
    effects = _rows(tables, "GrantedEffects")
    gems, skill_gems = _rows(tables, "GemEffects"), _rows(tables, "SkillGems")
    type_ids = [r["Id"] for r in _rows(tables, "ActiveSkillType")]
    active = _rows(tables, "ActiveSkills")
    sets = _rows(tables, "GrantedEffectStatSets")
    missing = [s for s in (*SUPPORT_LEVEL, *GLOBAL_LEVEL) if s not in set(ids)]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    stat_levels = _stat_set_levels(tables, ids)
    played = {}
    for i, r in enumerate(_rows(tables, "GrantedEffectsPerLevel")):
        e = _int(r["GrantedEffect"], f"GrantedEffectsPerLevel[{i}].GrantedEffect", 0, len(effects))
        played.setdefault(e, set()).add(_int(r["Level"], f"GrantedEffectsPerLevel[{i}].Level", 1))

    def gem_effects(gem_row, w):
        """(primary effect rows, additional effect rows) of every GemEffects entry of a SkillGems row."""
        out = []
        for ref in skill_gems[_int(gem_row, w, 0, len(skill_gems))]["GemEffects"]:
            g = gems[_int(ref, w, 0, len(gems))]
            out.append((_int(g["GrantedEffect"], w, 0, len(effects)),
                        [_int(a, w, 0, len(effects)) for a in g["AdditionalGrantedEffects"]]))
        return out

    exp_type = {}
    grants = []

    def grant(kind, source, gem_row, w, **extra):
        if gem_row is None:
            return
        tier = skill_gems[_int(gem_row, w, 0, len(skill_gems))]["Tier"]
        t = skill_gems[gem_row]["ItemExperienceType"]
        listed = []
        for primary, more in gem_effects(gem_row, w):
            for role, e in [("primary", primary)] + [("additional", a) for a in more]:
                exp_type.setdefault(e, t)
                listed.append({"effect_id": effects[e]["Id"], "role": role})
        grants.append({"kind": kind, "source": source, "tier": tier, "effects": listed, **extra})

    for i, r in enumerate(_rows(tables, "PassiveSkills")):
        if r["GrantedSkill"] is not None:
            grant("node", f"node/{_int(r['PassiveSkillGraphId'], f'PassiveSkills[{i}]')}", r["GrantedSkill"],
                  f"PassiveSkills[{i}].GrantedSkill", passive_id=r["Id"])
    mods = _rows(tables, "Mods")

    def mod_stats(row, w):
        m = mods[_int(row, w, 0, len(mods))]
        return m["Id"], [ids[s] for s in (m[f"Stat{k}"] for k in range(1, 9)) if s is not None]

    for i, r in enumerate(_rows(tables, "ModGrantedSkills")):
        mod, stats = mod_stats(r["Mod"], f"ModGrantedSkills[{i}].Mod")
        grant("mod", f"mod/{mod}", r["Skill"], f"ModGrantedSkills[{i}].Skill", mod_stats=stats)
    for i, r in enumerate(_rows(tables, "CharacterSkillDisplayMods")):
        mod, stats = mod_stats(r["Mod"], f"CharacterSkillDisplayMods[{i}].Mod")
        grant("display_mod", f"mod/{mod}", r["SkillGem"], f"CharacterSkillDisplayMods[{i}].SkillGem", mod_stats=stats)
    bases = _rows(tables, "BaseItemTypes")
    for i, r in enumerate(_rows(tables, "ItemInherentSkills")):
        base = bases[_int(r["BaseItemType"], f"ItemInherentSkills[{i}].BaseItemType", 0, len(bases))]["Id"]
        for gem in r["SkillsGranted"]:
            grant("base", f"base/{base}", gem, f"ItemInherentSkills[{i}].SkillsGranted")

    by_effect = {}
    for row, e in enumerate(effects):
        by_effect[e["Id"]] = row
    wanted = {by_effect[x["effect_id"]] for g in grants for x in g["effects"]}
    # Supports: every effect of a gem row, by its experience type, so a support's own level rows resolve.
    for gem_row, sg in enumerate(skill_gems):
        for primary, more in gem_effects(gem_row, f"SkillGems[{gem_row}]"):
            for e in [primary] + more:
                if effects[e]["IsSupport"]:
                    exp_type.setdefault(e, sg["ItemExperienceType"])
                    wanted.add(e)
    out = {}
    for row in sorted(wanted):
        e = effects[row]
        refs = [e["StatSet"]] + list(e["AdditionalStatSets"] or ())
        if any(type(s) is not int or not 0 <= s < len(sets) for s in refs):
            raise ValueError(f"GrantedEffects[{row}]: stat set out of range")
        types = []
        if e["ActiveSkill"] is not None and not e["IsSupport"]:
            a = active[_int(e["ActiveSkill"], f"GrantedEffects[{row}].ActiveSkill", 0, len(active))]
            types = sorted(type_ids[_int(t, "ActiveSkills.ActiveSkillTypes", 0, len(type_ids))]
                           for t in a["ActiveSkillTypes"])
        levels = sorted(played.get(row, ()))
        parts = []
        for ref in refs:
            const = {ids[_int(s, "ConstantStats", 0, len(ids))]: v for s, v in zip(sets[ref]["ConstantStats"],
                                                                                sets[ref]["ConstantStatsValues"])}
            by_level = {str(lv): stat_levels[ref, lv] for lv in levels if (ref, lv) in stat_levels}
            parts.append({"set_row": ref, "constants": const, "levels": by_level})
        if e["IsSupport"]:
            parts = [{**p, "levels": {k: {"additional": {s: v for s, v in lv["additional"].items() if s in SUPPORT_LEVEL}}
                                      for k, lv in p["levels"].items()},
                      "constants": {s: v for s, v in p["constants"].items() if s in SUPPORT_LEVEL}} for p in parts[:1]]
        out[e["Id"]] = {"exp_type": exp_type.get(row), "support": bool(e["IsSupport"]), "types": types,
                        "levels": levels, "parts": parts}
    return {"schema": SCHEMA, "requirements": requirements(_rows(tables, "ItemExperiencePerLevel")),
            "support_level_stats": {s: list(t) for s, t in sorted(SUPPORT_LEVEL.items())},
            "global_level_stats": {s: list(t) for s, t in sorted(GLOBAL_LEVEL.items())},
            "grants": grants, "effects": out}


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (), TABLES)
    return {**build(raw["tables"]),
            "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest=None):
    """Validate a snapshot against `digest` (default the pinned hash)."""
    digest = PINNED_HASH if digest is None else digest
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict)):
        raise ValueError("invalid or stale granted skills snapshot")
    return snapshot


def grants_of(snapshot, source):
    """Grant entries of a source: "node/<graph id>", "mod/<mod id>" or "base/<base item id>"."""
    return [g for g in snapshot["grants"] if g["source"] == source]


def base_values(snapshot, effect_id, level, part=1):
    """Base values of one gem level of one stat set: constants, float stats (resolved), additional stats, base multiplier (basis
    points above 10000 is the client's own unit; the value is as stored) and base critical chances. Refused: an unknown effect,
    a level it lacks, a part it lacks."""
    entry = snapshot["effects"].get(effect_id)
    if entry is None:
        raise ValueError(f"unknown granted effect {effect_id!r}")
    if level not in entry["levels"]:
        raise ValueError(f"{effect_id}: no gem level {level}")
    if type(part) is not int or not 1 <= part <= len(entry["parts"]):
        raise ValueError(f"{effect_id}: no part {part}")
    p = entry["parts"][part - 1]
    row = p["levels"].get(str(level))
    if row is None:
        raise ValueError(f"{effect_id}: part {part} has no stat row at level {level}")
    return {"constants": dict(p["constants"]), **{k: (dict(v) if isinstance(v, dict) else v) for k, v in row.items()}}


def main():
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        import json
        args.out.write_text(json.dumps(snap), encoding="utf-8")
    print(snap["sources"]["steam_build"], len(snap["grants"]), "grants", len(snap["effects"]), "effects", content_hash(snap))


if __name__ == "__main__":
    main()
