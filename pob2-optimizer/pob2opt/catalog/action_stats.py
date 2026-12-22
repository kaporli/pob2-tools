"""Flight, timing and crowd control stats of skills and supports (#361, #353, #345), read from the client.

Per granted effect (active skill or support), the stats of `STATS` in each of its stat sets: the implicit stats (a flag, value 1), the
constant stats and the per-level stats of `GrantedEffectStatSets` and `GrantedEffectStatSetsPerLevel`. The numbers of the Blind, Maim,
Intimidate, Pinned, Recently and Culling Strike popups are read from their text. `combat.projectile_flight`, `combat.action_timing`
and `combat.crowd_control` read it. See docs/specs/action-rules.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.action_stats/1"

FLIGHT = ("projectile_number_to_split", "projectiles_cannot_split", "modifiers_to_number_of_projectiles_instead_apply_to_splitting",
          "projectiles_return", "attack_projectiles_return", "projectile_return_%_chance", "attack_projectiles_return_after_piercing_X_times",
          "projectiles_cannot_return", "returning_projectiles_always_pierce", "arrows_always_pierce_after_forking", "always_pierce",
          "projectile_chance_to_not_pierce_%", "chance_to_fork_extra_projectile_%", "base_chance_to_pierce_%",
          "projectile_chance_to_be_able_to_chain_from_terrain_%")
TIMING = ("base_skill_effect_duration", "base_secondary_skill_effect_duration", "fixed_skill_effect_duration", "skill_effect_duration_+%",
          "active_skill_quality_duration_+%_final", "support_more_duration_skill_effect_duration_+%_final",
          "support_reduced_duration_skill_effect_duration_+%_final", "support_limit_skill_effect_duration_+%_final",
          "support_chaotic_assassination_skill_effect_duration_+%_final",
          "support_swift_affliction_skill_effect_and_damaging_ailment_duration_+%_final",
          "base_cooldown_speed_+%", "base_cooldown_speed_+%_final", "support_cooldown_reduction_cooldown_recovery_+%",
          "grenade_skill_cooldown_speed_+%", "warcry_cooldown_speed_+%", "placing_traps_cooldown_recovery_+%",
          "added_cooldown_count_if_not_instant", "base_added_cooldown_count", "grenade_skill_cooldown_count_+", "trap_skill_added_cooldown_count",
          "support_double_number_of_cooldown_uses", "support_triple_number_of_cooldown_uses", "base_cooldown_modifier_ms",
          "unique_cooldown_modifier_ms", "base_minimum_channel_time_ms", "base_maximum_channel_time_ms",
          "channel_start_lock_cancelling_of_attack_time_%", "channel_start_lock_cancelling_of_cast_time_%",
          "channel_start_lock_cancelling_scales_with_attack_speed", "channel_start_lock_cancelling_scales_with_cast_speed",
          "maximum_channel_time_affected_by_attack_speed", "maximum_channel_time_affected_by_cast_speed",
          "maximum_channel_time_affected_by_duration_modifiers", "maximum_channel_time_unaffected_by_action_speed",
          "main_channelling_action_sustains_every_%_of_attack_time", "main_channelling_action_sustains_every_%_of_cast_time")
CONTROL = ("active_skill_hit_damage_stun_multiplier_+%_final", "support_overpower_hit_damage_stun_multiplier_+%_final",
           "support_brink_hit_damage_stun_multiplier_+%_final", "support_fury_hit_damage_stun_multiplier_+%_final",
           "support_ruthless_big_hit_stun_damage_+%_final", "active_skill_pins_as_though_dealt_damage_+%_final",
           "support_pin_pin_buildup_+%_final", "support_pin_pin_duration_+%_final", "support_pinned_pin_duration_+%_final",
           "support_pin_buildup_pin_instead_of_stun", "support_pin_physical_damage_can_pin", "base_all_damage_can_pin",
           "all_projectile_damage_can_pin", "all_spell_damage_can_pin", "base_physical_damage_can_pin", "base_fire_damage_can_pin",
           "base_cold_damage_can_pin", "base_lightning_damage_can_pin", "base_chaos_damage_can_pin", "cannot_pin", "cannot_stun",
           "cannot_heavy_stun", "cannot_daze", "base_chance_to_daze_%", "hit_damage_immobilisation_multiplier_+%", "blind_effect_+%",
           "attacks_chance_to_blind_on_hit_%", "global_chance_to_blind_on_hit_%", "cannot_inflict_blind", "maim_on_hit_%",
           "global_maim_on_hit", "cannot_inflict_maim", "chance_to_intimidate_on_hit_%", "kill_enemy_on_hit_if_under_10%_life",
           "base_culling_strike_threshold_+%", "stun_threshold_+%_while_channelling", "stun_threshold_+%_final_while_performing_action",
           "support_steadfast_stun_threshold_+%_final_while_channelling", "skill_cannot_be_stunned")
STATS = tuple(dict.fromkeys(FLIGHT + TIMING + CONTROL))
TABLES = (("Stats", ("Id",)), ("GrantedEffects", ("Id", "IsSupport", "StatSet", "AdditionalStatSets")),
          ("GrantedEffectStatSets", ("ImplicitStats", "ConstantStats", "ConstantStatsValues")),
          ("GrantedEffectStatSetsPerLevel", ("StatSet", "GemLevel", "FloatStats", "BaseResolvedValues", "AdditionalStats",
                                             "AdditionalStatsValues")), ("KeywordPopups", ("Id", "Definition")))
NUMBERS = {"blind_less_pct": ("Blind", r"causes (\d+)% less \[Accuracy[^\]]*\] Rating and \[Evasion"),
           "blind_duration_s": ("Blind", r"lasts for (\d+) seconds"),
           "maim_evasion_pct": ("Maim", r"and (\d+)% reduced \[Evasion"),
           "maim_duration_s": ("Maim", r"lasts for (\d+) seconds"),
           "intimidate_taken_pct": ("Intimidate", r"inflicts (\d+)% increased damage taken"),
           "intimidate_dealt_pct": ("Intimidate", r"and (\d+)% reduced damage dealt"),
           "intimidate_duration_s": ("Intimidate", r"default duration of (\d+) seconds"),
           "pinned_cannot_evade": ("Pinned", r"preventing them moving, being moved or \[Evasion\|(Evading)\]"),
           "recently_s": ("Recently", r"past (\d+) seconds"),
           "cull_normal_pct": ("CullingStrike", r"kill Normal enemies if their life is at (\d+)% or below"),
           "cull_magic_pct": ("CullingStrike", r"Magic enemies are instead killed at (\d+)%"),
           "cull_rare_pct": ("CullingStrike", r"Rare at (\d+)%"), "cull_unique_pct": ("CullingStrike", r"Unique at (\d+)%")}


def numbers(popups):
    """The numbers of the popups. Refuses a popup whose wording changed."""
    out = {}
    for key, (popup, pattern) in NUMBERS.items():
        m = re.search(pattern, popups.get(popup, ""))
        if not m:
            raise ValueError(f"the {popup} popup does not state {key}")
        out[key] = int(m.group(1)) if m.group(1).isdigit() else True
    return out


def _pairs(ids, values, wanted, where):
    if len(ids) != len(values):
        raise ValueError(f"{where}: stat and value lists differ in length")
    return {wanted[s]: v for s, v in zip(ids, values) if s in wanted and v}


def project(tables):
    """{effect id: {"support": bool, "parts": {"<1-based part>": {"constants": {stat: value}, "levels": {"<level>": {stat: value}}}}}}."""
    wanted = {i: r["Id"] for i, r in enumerate(tables["Stats"]) if r["Id"] in STATS}
    absent = set(STATS) - set(wanted.values())
    if absent:
        raise ValueError("stats missing from the client: " + ", ".join(sorted(absent)))
    sets, by_set = tables["GrantedEffectStatSets"], {}
    for i, row in enumerate(tables["GrantedEffectStatSetsPerLevel"]):
        where = f"GrantedEffectStatSetsPerLevel[{i}]"
        got = {**_pairs(row["FloatStats"], row["BaseResolvedValues"], wanted, where),
               **_pairs(row["AdditionalStats"], row["AdditionalStatsValues"], wanted, where)}
        if got:
            by_set.setdefault(row["StatSet"], {})[str(row["GemLevel"])] = got
    out = {}
    for effect in tables["GrantedEffects"]:
        parts = {}
        for k, ref in enumerate([effect["StatSet"], *(effect["AdditionalStatSets"] or ())], 1):
            if type(ref) is not int or not 0 <= ref < len(sets):
                continue
            row = sets[ref]
            const = {wanted[s]: 1 for s in row["ImplicitStats"] or () if s in wanted}
            const.update(_pairs(row["ConstantStats"], row["ConstantStatsValues"], wanted, f"GrantedEffectStatSets[{ref}]"))
            levels = by_set.get(ref, {})
            if const or levels:
                parts[str(k)] = {"constants": dict(sorted(const.items())), "levels": dict(sorted(levels.items(), key=lambda x: int(x[0])))}
        if parts:
            if effect["Id"] in out:
                raise ValueError(f"duplicate GrantedEffects Id {effect['Id']}")
            out[effect["Id"]] = {"support": bool(effect["IsSupport"]), "parts": parts}
    return dict(sorted(out.items()))


def capture(install, tools):
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    popups = {r["Id"]: r["Definition"].replace("\r", "") for r in raw["tables"]["KeywordPopups"]}
    return {"schema": SCHEMA, "rules": numbers(popups), "stats": list(STATS), "effects": project(raw["tables"]),
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("effects"), dict) or not isinstance(snapshot.get("rules"), dict)):
        raise ValueError("invalid or stale action stats snapshot")
    return snapshot


def rows(snapshot, skill, level, part=1, supports=()):
    """[(source, stat id, value)] of the skill's part (and the primary part's stats, which an additional part inherits when it lacks
    them: **model choice**) at a gem level, and of the primary part of each support ((effect id, level), ...). A support's level row that
    is absent leaves its constant stats."""
    def of(effect, lvl, p):
        entry = snapshot["effects"].get(effect, {}).get("parts", {}).get(str(p))
        return {} if entry is None else {**entry["constants"], **entry["levels"].get(str(lvl), {})}

    own = of(skill, level, part)
    if part != 1:
        own = {**of(skill, level, 1), **own}
    out = [("skill:" + skill, stat, value) for stat, value in sorted(own.items())]
    for effect, lvl in supports:
        out += [("support:" + effect, stat, value) for stat, value in sorted(of(effect, lvl, 1).items())]
    return out


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["effects"]), content_hash(snap))


if __name__ == "__main__":
    main()
