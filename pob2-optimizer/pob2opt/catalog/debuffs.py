"""Armour Break, Exposure, Intimidate, Blind, Maim, Hinder, Crushed and Debilitate: what the client states (#378).

* KeywordPopups (each pattern must match once): Fully Broken Armour (seconds, increased Physical damage taken, the player's multiplier on
  Normal and Magic monsters), Sundered Armour, Exposure (magnitude, seconds, less effect by rarity), Blind, Maim, Hinder, Crushed,
  Intimidate and Debilitate.
* GameConstants: the duration of broken armour and the damage taken of a fully broken target. Both must equal the popup.
* Character.ot: `object_inherent_armour_break_amount_+%_final_against_<rarity>_monsters`. Must equal the popup's multipliers.
* Mods: `exposure_effect_on_self_+%_final_from_rarity` of the monster rarity modifiers. Must equal the popup.
* Skill stat sets that hold a stat of the vocabulary, and the support effects whose every stat is in it, with their cost multiplier per
  support level and the Support Gem Categories (families) of their gems.
The formulas of the executable (order, rounding, clamps) and their addresses are in docs/specs/enemy-debuffs.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files, read_tables
from ..domain.identity import content_hash

SCHEMA = "catalog.debuffs/1"
CHARACTER_OT = "metadata/characters/character.ot"
CONSTANTS = ("BaseBrokenArmourDurationMs", "SunderedArmourIncreasedPhysicalDamageTaken")
POPUPS = ("ArmourBreak", "SunderedArmour", "Exposure", "Blind", "Maim", "Hinder", "Crushed", "Intimidate", "Debilitate")
RARITIES = {"magic": "MonsterMagic", "rare": "MonsterRare", "unique": "MonsterUnique"}
OT_STAT = "object_inherent_armour_break_amount_+%_final_against_{}_monsters"
RARITY_STAT = "exposure_effect_on_self_+%_final_from_rarity"
TABLES = (("GameConstants", ("Id", "Value", "Divisor")), ("KeywordPopups", ("Id", "Definition")), ("Stats", ("Id",)),
          ("Mods", ("Id", *(f"Stat{k}" for k in range(1, 7)), *(f"Stat{k}Value" for k in range(1, 7)))),
          ("ActiveSkillType", ("Id",)),
          ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AllowedActiveSkillTypes", "ExcludedActiveSkillTypes")),
          ("GrantedEffectStatSets", ("ConstantStats", "ConstantStatsValues", "ImplicitStats")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "FloatStats", "AdditionalStats")),
          ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "CostMultiplier", "ReservationMultiplier")),
          ("SupportGemFamily", ("Id",)), ("SupportGems", ("SkillGem", "Family")), ("SkillGems", ("GemEffects",)),
          ("GemEffects", ("GrantedEffect", "AdditionalGrantedEffects")))
FAMILY_TABLES = (("GrantedEffects", ("Id", "IsSupport")), *TABLES[-4:])  # what `families` reads

# Engine vocabulary: stat id -> (role, scope). Scopes: "" any hit, "attack" and "spell" the skill's kind, "local" a hit of an attack with the
# weapon that holds the stat.
VOCAB = {
    # Armour Break
    "apply_X_armour_break_on_hit": ("break_flat", ""),
    "local_apply_X_armour_break_on_hit": ("break_flat", "local"),
    "global_apply_X_armour_break_on_crit": ("break_flat_crit", ""),
    "local_apply_X_armour_break_on_crit": ("break_flat_crit", "local"),
    "armour_break_physical_damage_%_dealt_as_armour_break": ("break_pct_physical", ""),
    "armour_break_equal_to_%_physical_damage_dealt_spells": ("break_pct_physical", "spell"),
    "armour_break_fire_damage_%_dealt_as_armour_break": ("break_pct_fire", ""),
    "chaos_damage_%_dealt_as_armour_break": ("break_pct_chaos", ""),
    "armour_break_damage_%_dealt_as_armour_break": ("break_pct_all", ""),
    "local_armour_break_damage_%_dealt_as_armour_break": ("break_pct_all", "local"),
    "crushed_target_%_physical_damage_taken_as_armour_break": ("break_pct_crushed", ""),
    "armour_break_amount_+%": ("break_inc", ""),
    "armour_break_+%_on_critical_strikes": ("break_inc_crit", ""),
    "support_increased_armour_break_armour_break_amount_+%_final": ("break_more", ""),
    "armour_break_and_sundered_armour_duration_+%": ("break_duration", ""),
    "broken_armour_and_sundered_armour_debuff_effect_+%": ("break_effect", ""),
    "fully_broken_armour_and_sundered_armour_you_inflict_also_applies_to_fire_damage": ("break_types_fire", ""),
    "fully_broken_armour_and_sundered_armour_you_inflict_also_applies_to_cold_damage": ("break_types_cold", ""),
    "fully_broken_armour_and_sundered_armour_you_inflict_also_applies_to_lightning_damage": ("break_types_lightning", ""),
    "fully_broken_armour_and_sundered_armour_you_inflict_also_applies_to_cold_and_lightning_damage": ("break_types_cold_lightning", ""),
    "fully_broken_armour_and_sundered_armour_you_inflict_applies_to_all_damage": ("break_types_all", ""),
    "local_chance_%_to_inflict_sundered_armour_on_hit": ("sunder_chance", "local"),
    "support_hits_inflict_sundered_armour_on_hit": ("sunder_always", ""),
    "support_demolisher_physical_damage_taken_+%_on_fully_armour_breaking_up_to_20%": ("demolish", ""),
    # Exposure
    "all_exposure_on_hit_magnitude": ("exposure_magnitude", ""),
    "inflict_all_exposure_on_hit": ("exposure_always", ""),
    "all_exposure_on_hit_for_duration_ms": ("exposure_ms", ""),
    "local_inflict_exposure_on_hit_%_chance": ("exposure_chance", "local"),
    "base_inflict_fire_exposure_on_hit_%_chance": ("exposure_chance_fire", ""),
    "base_inflict_cold_exposure_on_hit_%_chance": ("exposure_chance_cold", ""),
    "base_inflict_lightning_exposure_on_hit_%_chance": ("exposure_chance_lightning", ""),
    "inflict_lightning_exposure_on_crit": ("exposure_crit_lightning", ""),
    "local_apply_elemental_exposure_on_full_armour_break": ("exposure_on_break", "local"),
    "enemies_in_presence_have_exposure": ("exposure_presence", ""),
    "exposure_effect_+%": ("exposure_effect", ""),
    "exposure_you_inflict_lowers_affected_resistance_by_extra_%": ("exposure_extra", ""),
    "cold_exposure_you_inflict_lowers_cold_resistance_by_extra_%": ("exposure_extra_cold", ""),
    # Intimidate, Blind, Maim, Hinder, Crushed
    "chance_to_intimidate_on_hit_%": ("intimidate_chance", ""),
    "boosted_skills_%_chance_to_intimidate_on_hit": ("intimidate_chance", ""),
    "intimidate_enemy_on_block_for_duration_ms": ("intimidate_block_ms", ""),
    "permanently_intimidate_enemy_on_block": ("intimidate_block_always", ""),
    "base_intimidate_effect_+%": ("intimidate_effect", ""),
    "effect_of_initimidate_applied_by_boosted_skills_+%": ("intimidate_effect", ""),
    "global_chance_to_blind_on_hit_%": ("blind_chance", ""),
    "attacks_chance_to_blind_on_hit_%": ("blind_chance", "attack"),
    "local_chance_to_blind_on_hit_%": ("blind_chance", "local"),
    "%_chance_to_blind_on_critical_strike": ("blind_crit", ""),
    "enemies_in_presence_are_blinded": ("blind_presence", ""),
    "blind_effect_+%": ("blind_effect", ""),
    "blind_duration_+%": ("blind_duration", ""),
    "maim_on_hit_%": ("maim_chance", "attack"),
    "local_maim_on_hit_%": ("maim_chance", "local"),
    "global_maim_on_hit": ("maim_always", ""),
    "local_always_maim_on_crit": ("maim_crit", "local"),
    "spells_chance_to_hinder_on_hit_%": ("hinder_chance", "spell"),
    "hinder_duration_+%": ("hinder_duration", ""),
    "local_crush_on_hit": ("crush_always", "local"),
    "chance_to_crush_on_hit_%": ("crush_chance", ""),
    "support_knights_ferocity_crush_on_hit_ms": ("crush_ms", ""),
    # Resistance rules of the hit itself, for supports and for the wordings round 3 does not read
    "base_reduce_enemy_fire_resistance_%": ("pen_fire", "support"),
    "base_reduce_enemy_cold_resistance_%": ("pen_cold", "support"),
    "base_reduce_enemy_lightning_resistance_%": ("pen_lightning", "support"),
    "hits_ignore_enemy_fire_resistance": ("ignore_fire", ""),
    "hits_treat_enemy_fire_resistance_as_x%": ("treat_fire", ""),
    "hits_treat_enemy_cold_resistance_as_x%": ("treat_cold", ""),
    "hits_treat_enemy_lightning_resistance_as_x%": ("treat_lightning", ""),
    "treat_enemy_resistances_as_negated_on_elemental_damage_hit_%_chance": ("negate_chance", ""),
}
# A condition the build cannot show: the stat counts when the scenario declares it.
CONDITION = {"boosted_skills_%_chance_to_intimidate_on_hit": "boosted", "effect_of_initimidate_applied_by_boosted_skills_+%": "boosted",
             "enemies_in_presence_have_exposure": "enemy_in_presence", "enemies_in_presence_are_blinded": "enemy_in_presence"}
# A hit with one of these ends or prevents the state it uses: refused, not guessed.
CONSUMES = ("active_skill_consume_enemy_fully_broken_armour_to_gain_damage_+%_final", "consume_enemy_fully_broken_armour_to_guarantee_crit",
            "support_gem_consume_enemy_fully_broken_armour_to_gain_damage_+%_final", "cannot_break_armour")
STATS = tuple(sorted(VOCAB))


def _nums(text, pattern, what):
    found = re.findall(pattern, re.sub(r"\s+", " ", text))
    if len(found) != 1:
        raise ValueError(f"popup text lacks {what}")
    return [int(x) for x in (found[0] if isinstance(found[0], tuple) else (found[0],))]


def rules_from_text(p):
    """The numbers the popups state. A pattern that does not match exactly once refuses the snapshot."""
    out = {}

    def put(names, popup, pattern):
        out.update(zip(names, _nums(p[popup], pattern, f"{popup}: {names[0]}")))
    put(("broken_seconds",), "ArmourBreak", r"is Fully Broken for (\d+) seconds")
    put(("broken_physical_taken",), "ArmourBreak", r"take (\d+)% increased \[Physical\] damage from \[Hit\|Hits\]")
    put(("break_times_normal", "break_times_magic"), "ArmourBreak",
        r"Players Break (\d+) times Armour against Normal Monsters and (\d+) times Armour against Magic Monsters")
    put(("sundered_physical_taken",), "SunderedArmour", r"by an additional (\d+)%")
    put(("exposure_points", "exposure_seconds"), "Exposure", r"lowers \[Resistances\] by -(\d+)% and lasts for (\d+) seconds")
    for r in RARITIES:
        put((f"exposure_less_{r}",), "Exposure", rf"(\d+)% less Exposure effect on {r.capitalize()} monsters")
    put(("blind_less", "blind_seconds"), "Blind",
        r"causes (\d+)% less \[Accuracy\|Accuracy\] Rating and \[Evasion\|Evasion\] Rating, and lasts for (\d+) seconds")
    put(("maim_slow", "maim_evasion", "maim_seconds"), "Maim",
        r"suffer from (\d+)% \[Slow\|Slower\] Movement Speed and (\d+)% reduced \[Evasion\|Evasion Rating\]\. Maim lasts for (\d+) seconds")
    put(("hinder_slow", "hinder_seconds"), "Hinder", r"movement speed by (\d+)% unless otherwise specified\. Hinder lasts for (\d+) seconds")
    put(("crushed_reduction",), "Crushed", r"lowers \[Physical\] Damage Reduction by (\d+)%")
    put(("crushed_seconds",), "Crushed", r"lasts for (\d+) seconds")
    put(("intimidate_taken", "intimidate_dealt", "intimidate_seconds"), "Intimidate",
        r"inflicts (\d+)% increased damage taken and (\d+)% reduced damage dealt, and has a default duration of (\d+) seconds")
    put(("debilitate_slow", "debilitate_dealt", "debilitate_seconds"), "Debilitate",
        r"inflicts (\d+)% reduced movement speed and (\d+)% reduced damage dealt\. Unless specified, Debilitate lasts (\d+) second")
    return out


def parse_ot(text):
    """{rarity: percent} of the inherent Armour Break multipliers in Character.ot (0 for a rarity the file does not name)."""
    out = {}
    for rarity in ("normal", "magic", "rare", "unique"):
        found = re.findall(r"^\s*" + re.escape(OT_STAT.format(rarity)) + r"\s*=\s*(-?\d+)\s*$", text.replace("\r", ""), re.M)
        if len(found) > 1:
            raise ValueError(f"Character.ot names {OT_STAT.format(rarity)} more than once")
        out[rarity] = int(found[0]) if found else 0
    return out


def supports(tables, stat_ids):
    """{support effect id: {"stats": {id: value}, "allowed", "excluded", "cost_pct": [[level, percent], ...]}} of the supports whose every
    stat is in the vocabulary and constant. A support that also changes a reservation is left out."""
    types = [r["Id"] for r in tables["ActiveSkillType"]]
    per_level = {r["StatSet"] for r in tables["GrantedEffectStatSetsPerLevel"] if r["FloatStats"] or r["AdditionalStats"]}
    costs, out = {}, {}
    for r in tables["GrantedEffectsPerLevel"]:
        costs.setdefault(r["GrantedEffect"], {})[r["Level"]] = (r["CostMultiplier"], r["ReservationMultiplier"])
    for i, e in enumerate(tables["GrantedEffects"]):
        if not e["IsSupport"] or type(e["StatSet"]) is not int or not 0 <= e["StatSet"] < len(tables["GrantedEffectStatSets"]):
            continue
        row, stats = tables["GrantedEffectStatSets"][e["StatSet"]], {}
        for s, v in [*zip(row["ConstantStats"], row["ConstantStatsValues"]), *((s, 1) for s in row["ImplicitStats"])]:
            stats[stat_ids[s]] = stats.get(stat_ids[s], 0) + v
        cost = sorted(costs.get(i, {}).items())
        if stats and set(stats) <= set(VOCAB) and e["StatSet"] not in per_level and cost and all(c > 0 and r == 100 for _, (c, r) in cost):
            out[e["Id"]] = {"stats": dict(sorted(stats.items())), "allowed": [types[t] for t in e["AllowedActiveSkillTypes"]],
                            "excluded": [types[t] for t in e["ExcludedActiveSkillTypes"]], "cost_pct": [[lv, c] for lv, (c, _) in cost]}
    return dict(sorted(out.items()))


def families(tables, ids):
    """{family: [support effect id]}: every support of the Support Gem Categories that hold one of `ids`. The client lets a skill have one
    support of a category (popup SupportGemCategory). A support effect no gem grants is in none."""
    out = {}
    for s in tables["SupportGems"]:
        for ref in tables["SkillGems"][s["SkillGem"]]["GemEffects"]:
            gem = tables["GemEffects"][ref]
            for e in (gem["GrantedEffect"], *gem["AdditionalGrantedEffects"]):
                if type(e) is int and 0 <= e < len(tables["GrantedEffects"]) and tables["GrantedEffects"][e]["IsSupport"]:
                    for f in s["Family"]:
                        out.setdefault(tables["SupportGemFamily"][f]["Id"], set()).add(tables["GrantedEffects"][e]["Id"])
    return {f: sorted(held) for f, held in sorted(out.items()) if held & set(ids)}


def build(constants, popups, ot, rarity, stat_ids, support_rows, skills, support_families):
    """The snapshot body (pure; `capture` reads the client). constants: {id: value}; ot: `parse_ot`; rarity: {rarity: percent}."""
    known = set(stat_ids)
    missing = [s for s in (*STATS, *CONSUMES, RARITY_STAT) if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    rules = rules_from_text(popups)
    if constants["BaseBrokenArmourDurationMs"] != rules["broken_seconds"] * 1000:
        raise ValueError("the broken armour duration of the popup differs from GameConstants")
    if constants["SunderedArmourIncreasedPhysicalDamageTaken"] != rules["broken_physical_taken"]:
        raise ValueError("the broken armour damage taken of the popup differs from GameConstants")
    for r in ("normal", "magic"):
        if 100 + ot[r] != 100 * rules[f"break_times_{r}"]:
            raise ValueError(f"the {r} monster Armour Break of the popup differs from Character.ot")
    for r in RARITIES:
        if rarity.get(r) != -rules[f"exposure_less_{r}"]:
            raise ValueError(f"the {r} monster Exposure effect of the popup differs from Mods")
    return {"schema": SCHEMA, "rules": rules, "break_final": ot, "exposure_final": {"normal": 0, **rarity},
            "supports": support_rows, "skills": skills, "families": support_families}


def project_skills(tables, levels, parts):
    """[{"effect_id", "level", "part", "stats"}] of the stat sets that hold a vocabulary stat; a later part also takes the primary set's."""
    from .skill_conversions import _hits, _stat_ids
    ids, out, primary = _stat_ids(tables), [], {}
    rx = re.compile("^(" + "|".join(re.escape(s) for s in (*STATS, *CONSUMES)) + ")$")

    def row(e, level, part, found):
        totals = {}
        for s, v in found:
            totals[s] = totals.get(s, 0) + v
        if totals:
            out.append({"effect_id": e, "level": level, "part": part, "stats": dict(sorted(totals.items()))})
    for lv in levels:
        found = primary[lv["effect_id"], lv["level"]] = _hits(tables, ids, lv["set_row"], lv["stat_level_row"], rx)
        row(lv["effect_id"], lv["level"], 1, found)
    for p in parts:
        found = _hits(tables, ids, p["set_row"], p["stat_level_row"], rx)
        row(p["effect_id"], p["level"], p["part"], found + primary[p["effect_id"], p["level"]])
    return out


def capture_families(install, tools, ids):
    """`families` of the support effect ids, from the client."""
    return families(read_files(install, tools, (), FAMILY_TABLES)[3]["tables"], ids)


def capture(install, tools):
    from .stat_sets import project_parts
    from .typed_damage import build as typed_build
    steam, versions, digest, raw = read_files(install, tools, (CHARACTER_OT,), TABLES)
    if raw["contents"].get(CHARACTER_OT) is None:
        raise ValueError(f"{CHARACTER_OT} not found in the client")
    t = raw["tables"]
    ids = [r["Id"] for r in t["Stats"]]
    constants = {r["Id"]: r["Value"] for r in t["GameConstants"] if r["Id"] in CONSTANTS and r["Divisor"] == 1}
    popups = {r["Id"]: r["Definition"] for r in t["KeywordPopups"] if r["Id"] in POPUPS}
    lacking = [x for x in CONSTANTS if x not in constants] + [x for x in POPUPS if x not in popups]
    if lacking:
        raise ValueError("the client lacks " + ", ".join(lacking))
    rarity = {}
    for r in t["Mods"]:
        for k in range(1, 7):
            if r[f"Stat{k}"] is not None and ids[r[f"Stat{k}"]] == RARITY_STAT:
                name = next((n for n, prefix in RARITIES.items() if re.fullmatch(prefix + r"\d+", r["Id"])), None)
                if name is None or name in rarity:
                    raise ValueError(f"unexpected monster modifier {r['Id']} with {RARITY_STAT}")
                rarity[name] = r[f"Stat{k}Value"][0]
    typed = read_tables(install, tools, typed3=True)
    data = typed_build(typed, "catalog.typed_damage/3")
    tables = typed[-1]["tables"]
    skills = project_skills(tables, data["levels"], project_parts(tables, data["levels"]))
    held = supports(t, ids)
    body = build(constants, popups, parse_ot(raw["contents"][CHARACTER_OT]), rarity, ids, held, skills, families(t, held))
    return {**body, "sources": {"steam_build": steam, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                                "bundles": raw["bundles"]}}


def load(snapshot, digest):
    """The snapshot with `skill_stats` {(effect id, level, part): {stat: value}}; a changed or hand-edited one is refused."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("rules"), dict)):
        raise ValueError("invalid or stale debuffs snapshot")
    return {**snapshot, "skill_stats": {(r["effect_id"], r["level"], r["part"]): r["stats"] for r in snapshot["skills"]}}


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["skills"]), len(snap["supports"]), content_hash(snap))


if __name__ == "__main__":
    main()
