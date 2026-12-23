"""Client data of the minion score that `catalog.minion_stats` does not hold (#330): revive times, buff values from the client's
popups, shade constants, minion support stats, and the timing of the minions' own effects.

Sources, all read from the installed client:
* Metadata/Characters/Character.ot: `global_resummon_time_ms`, `global_companion_resummon_time_ms`, `base_presence_radius`.
* KeywordPopups Reviving, Onslaught, UnholyMight, Gigantic, SoulEater, PuppetMaster, Recently, Shade: the numbers they state. The text
  itself is not kept.
* GameConstants BaseShadeLifetimeMs, BaseMaximumNumberOfShadesLimit.
* GrantedEffects.CastTime, GrantedEffectsPerLevel Cooldown, StoredUses, AttackSpeedMultiplier of the effects of the varieties of
  `catalog.minion_stats`, of the command skills and of the player's offerings.
* `catalog.minion_effects`: spell base damage, commands and varieties without an AI.
* GrantedEffectStatSets of the supports that carry one of `SUPPORT_STATS`, and the ids of all supports.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..combat.curses import SKILL_FINAL, SKILL_INC
from ..domain.identity import content_hash
from . import minion_effects
from .minion_stats import ART_TABLES, VARIETY_MARK, linked_varieties

SCHEMA = "catalog.minion_model/3"
CHARACTER_OT = "metadata/characters/character.ot"
OT_STATS = ("global_resummon_time_ms", "global_companion_resummon_time_ms", "base_presence_radius")
CONSTANTS = ("BaseShadeLifetimeMs", "BaseMaximumNumberOfShadesLimit")
TABLES = (
    ("Stats", ("Id",)),
    ("GameConstants", ("Id", "Value", "Divisor")),
    ("KeywordPopups", ("Id", "Definition")),
    ("MonsterVarieties", ("Id", "GrantedEffects", "AISFile")),
    ("GrantedEffects", ("Id", "IsSupport", "StatSet", "CastTime", "ActiveSkill", "MinionType")),
    ("ActiveSkills", ("Id", "ActiveSkillTypes", "DisplayedName")),
    ("ActiveSkillType", ("Id",)),
    ("MinionType", ("Id",)),
    *ART_TABLES,
    ("GrantedEffectsPerLevel", ("GrantedEffect", "Level", "Cooldown", "StoredUses", "AttackSpeedMultiplier")),
    ("GrantedEffectStatSets", ("Id", "ImplicitStats", "ConstantStats", "ConstantStatsValues", *minion_effects.SET_COLUMNS)),
    *minion_effects.TABLES,
)
# popup id -> ((name, pattern), ...); each pattern's groups are the integers the text states
POPUPS = {
    "Reviving": (("timer_s", r"adds up to (\d+) seconds to the Reviving"), ("second_death_divisor", r"2nd \[Minion\] death adds 4 seconds \(8/(\d+)\)"),
                 ("heal_delay_s", r"have not taken damage for (\d+) seconds")),
    "Onslaught": (("skill_speed", r"grants (\d+)% increased \[SkillSpeed\|Skill Speed\]"), ("duration_s", r"lasts (\d+) seconds")),
    "UnholyMight": (("gain_as_chaos", r"grants (\d+)% of all damage as"),),
    "Gigantic": (("more_life", r"have (\d+)% more Maximum Life"), ("more_damage", r"Life, (\d+)% more Damage")),
    "SoulEater": (("skill_speed_per_soul", r"grants (\d+)% increased \[SkillSpeed"), ("maximum_souls", r"up to (\d+) eaten Souls")),
    "PuppetMaster": (("command_speed", r"(\d+)% increased Skill Speed with Command Skills"),
                     ("command_damage", r"deal (\d+)% increased damage with Command Skills"),
                     ("minion_speed", r"Minions have (\d+)% increased Skill Speed"), ("duration_s", r"duration of (\d+) seconds"),
                     ("maximum_stacks", r"Maximum (\d+) stacks")),
    "Recently": (("seconds", r"past (\d+) seconds"),),
    "Shade": (("duration_s", r"default duration of (\d+) seconds"), ("limit", r"default Shade \[Limit\] of (\d+)")),
}
# Support stats the minion score reads (`combat.minion_mods`, durations by `combat.curses`), so the snapshot holds the supports that carry them.
SUPPORT_STATS = frozenset({
    *SKILL_INC, *SKILL_FINAL,
    "support_command_skill_damage_+%_final", "minion_command_skill_cooldown_speed_+%", "support_minion_damage_with_non_command_skills_+%_final",
    "feeding_frenzy_minion_damage_+%_final", "feeding_frenzy_minion_damage_taken_+%_final", "support_meat_shield_minion_damage_+%_final",
    "support_minion_defensive_stance_minion_damage_taken_+%_final", "support_trusty_companion_minion_life_+%_final",
    "support_loyalty_parent_damage_takes_%_from_companion_life", "support_shade_maximum_life_+%_final", "support_shade_all_elemental_resistance_%",
    "support_undead_minion_damage_+%_final_per_different_persistent_undead_minion", "support_minions_ignite_for_%_max_life",
    "minion_fire_damage_%_of_maximum_life_taken_per_minute", "minion_elemental_resistance_%", "minion_fire_damage_resistance_%",
    "supported_minion_skill_gem_level_+", "minion_critical_strike_chance_+%_per_recent_attack_crit_up_to_cap",
    "minion_critical_strike_chance_+%_per_recent_attack_crit_cap", "minion_critical_strike_multiplier_+_per_recent_attack_crit_up_to_cap",
    "minion_critical_strike_multiplier_+_per_recent_attack_crit_cap", "minions_cannot_be_damaged", "minions_deal_no_damage",
    "support_minion_damage_spirit_cost_minion_damage_+%_while_missing_mana", "minions_are_gigantic", "companions_are_gigantic",
    "support_last_gasp_duration_ms", "support_last_gasp_attack_and_cast_speed_+%_while_undying",
    "companion_evasion_rating_+_per_10_summoner_evasion_rating", "minion_gain_unholy_might_for_X_ms_on_command",
    "support_crazed_minions_non_skill_base_all_damage_%_to_gain_as_cold_if_revived_recently",
    "support_crazed_minions_minion_non_skill_base_physical_damage_%_to_convert_to_cold_if_revived_recently",
    "support_crazed_minions_minion_hit_damage_freeze_multiplier_+%_final_if_revived_recently"})


def popup_values(popups):
    """{popup id: {name: int}} of the numbers `POPUPS` names; a popup that no longer states one is an error."""
    out = {}
    for pid, wanted in POPUPS.items():
        text = popups.get(pid)
        if text is None:
            raise ValueError(f"KeywordPopups lacks {pid}")
        row = {}
        for name, pattern in wanted:
            m = re.search(pattern, text)
            if m is None:
                raise ValueError(f"KeywordPopups {pid}: {name} not found")
            row[name] = int(m[1])
        out[pid] = row
    return out


def build(t, ot_text):
    """The snapshot body from the tables and Character.ot."""
    stats = [r["Id"] for r in t["Stats"]]
    ot = {}
    for line in ot_text.replace("\r", "").split("\n"):
        m = re.match(r"^\s*(\S+) = (-?\d+)\s*$", line)
        if m and m[1] in OT_STATS:
            ot[m[1]] = int(m[2])
    if sorted(ot) != sorted(OT_STATS):
        raise ValueError("Character.ot lacks one of " + ", ".join(OT_STATS))
    constants = {r["Id"]: r["Value"] // r["Divisor"] for r in t["GameConstants"] if r["Id"] in CONSTANTS}
    if sorted(constants) != sorted(CONSTANTS):
        raise ValueError("GameConstants lacks one of " + ", ".join(CONSTANTS))
    kinds = [r["Id"] for r in t["ActiveSkillType"]]
    effects = t["GrantedEffects"]
    linked = set(linked_varieties(t).values())
    varieties = [r for i, r in enumerate(t["MonsterVarieties"]) if VARIETY_MARK in r["Id"] or i in linked]
    wanted = {e for r in varieties for e in r["GrantedEffects"]}
    for i, g in enumerate(effects):
        if g["ActiveSkill"] is not None and "CommandsMinions" in {kinds[x] for x in t["ActiveSkills"][g["ActiveSkill"]]["ActiveSkillTypes"]}:
            wanted.add(i)
    offerings = {i for i, g in enumerate(effects) if g["ActiveSkill"] is not None and g["Id"].endswith("OfferingPlayer")
                 and "Offering" in {kinds[x] for x in t["ActiveSkills"][g["ActiveSkill"]]["ActiveSkillTypes"]}}
    first = {}
    for r in t["GrantedEffectsPerLevel"]:
        e = r["GrantedEffect"]
        if e in wanted | offerings and (e not in first or r["Level"] < first[e]["Level"]):
            first[e] = r
    timing = {effects[e]["Id"]: {"cast_ms": effects[e]["CastTime"], "cooldown_ms": r["Cooldown"], "stored_uses": r["StoredUses"],
                                 "attack_speed_multiplier": r["AttackSpeedMultiplier"]} for e, r in first.items()}
    supports = {}
    for g in effects:
        if not g["IsSupport"] or g["StatSet"] is None:
            continue
        s = t["GrantedEffectStatSets"][g["StatSet"]]
        got = {stats[i]: v for i, v in zip(s["ConstantStats"], s["ConstantStatsValues"])}
        got.update({stats[i]: 1 for i in s["ImplicitStats"]})
        got = {k: v for k, v in got.items() if k in SUPPORT_STATS}
        if got:
            supports[g["Id"]] = got
    return {"schema": SCHEMA, "ot": ot, "constants": constants, "popups": popup_values({r["Id"]: r["Definition"] for r in t["KeywordPopups"]}),
            "timing": timing, "effects": minion_effects.capture(t, stats, wanted, varieties), "supports": supports,
            "support_ids": sorted(g["Id"] for g in effects if g["IsSupport"])}


def capture(install, tools):
    steam, versions, digest, raw = read_files(install, tools, (CHARACTER_OT,), TABLES)
    if raw["contents"].get(CHARACTER_OT) is None:
        raise ValueError(f"{CHARACTER_OT} not found in the client")
    return {**build(raw["tables"], raw["contents"][CHARACTER_OT]),
            "sources": {"steam_build": steam, "tools": versions, "schema_sha256": digest, "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    """The snapshot, checked against its hash."""
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest:
        raise ValueError("invalid or stale minion model snapshot")
    if any(type(v) is not int or v <= 0 for v in list(snapshot["ot"].values()) + list(snapshot["constants"].values())):
        raise ValueError("minion model: a base time, radius or limit must be a positive integer")
    return snapshot


if __name__ == "__main__":
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snapshot, separators=(",", ":"), sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
