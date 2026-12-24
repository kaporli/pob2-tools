"""The monsters behind the minions whose monster is a choice or a draw, and the own stats of every minion's monster (#330).

`catalog.minion_stats` holds the player summoned varieties. This snapshot holds every monster the client lets be a minion, so a spectre, a
tamed beast or a bound undead has the life, defences and own stats of the declared monster. Sources:

* MonsterVarieties, byte 0x2a3 of a row (the pinned schema calls it NotSpectre): the monster loader 0x21f4d20 sets the stat
  `cannot_be_used_as_minion` from it, and 0x1e611a0 turns a spectre skill of such a monster off. The other rows are the monsters here.
* MonsterVarieties.MonsterCategory: a tamed monster is of the category the client text of the capture skill names.
* TotemDefenderVarieties: the monsters of Ancestral Spirits, with a weight. Characters.DeadRinger: one monster per class. SpectreOverrides: the
  monster that is summoned for a bound one.
* A monster's own stats: its Mods and Special_Mods and the Stats blocks of its .ot file and the files that one extends. What a stance (Mods2)
  changes is in `stances`: the score names it and does not read it. A stat that touches neither
  life nor defences (`OTHER`) is left out here; what is kept is read or refused by `combat.minion_own`.
* The object file is the one BaseMonsterTypeIndex names, else the one of the monster's own id (`_object`). A monster with neither is left out and
  named in `no_object_file`.
* Mods whose id starts with PlayerMonster: the versions of the rare monster modifiers a captured monster keeps (at most `KEPT`, client text).
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, replace

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import monster_resistances
from .minion_stats import ART_TABLES, VARIETY_MARK, Variety, _one, linked_varieties

SCHEMA = "catalog.minion_monsters/2"  # 2: the resistance rows whole, not the first value of a sum
ROOT_ID = "Metadata/Monsters/"
BASE = "metadata/monsters/monster.ot"
CATEGORIES = ("Beast", "Undead")
KEPT = 4
MOD_PREFIX = "PlayerMonster"
STAT_SLOTS = 8
MOD_COLUMNS = ("Mods", "Special_Mods")  # the lists the monster loader (0x21f4d20) walks, whole
STANCES = "Mods2"  # one modifier per stance, in order: a list can hold the same one twice, so it is never a sum
EMPTY_COLUMNS = ("Part1_Mods", "Part2_Mods", "Endgame_Mods")  # of parts of the campaign; no monster has one
SCALING = "additional_life_scaling_index"  # names a row of AdditionalLifeScaling, which names a table of life percents per level
TABLES = (
    ("Stats", ("Id",)),
    ("MonsterVarieties", ("Id", "MonsterType", "LifeMultiplier", "DamageMultiplier", "AttackSpeed", "AttackCrit", "BaseMonsterTypeIndex", "NotSpectre",
                          "MonsterCategory", "Mods", STANCES, "Special_Mods", *EMPTY_COLUMNS)),
    ("MonsterTypes", ("Id", "Armour", "Evasion", "EnergyShieldFromLife", "DamageSpread", "MonsterResistances", "BaseDamageIgnoresAttackSpeed")),
    monster_resistances.TABLE,
    ("MonsterCategories", ("Name",)),
    ("Mods", ("Id", *(f"Stat{n}" for n in range(1, STAT_SLOTS + 1)), *(f"Stat{n}Value" for n in range(1, STAT_SLOTS + 1)))),
    ("SpectreOverrides", ("Monster", "Spectre")),
    ("TotemDefenderVarieties", ("Monster", "_col1")),
    ("Characters", ("Name", "DeadRinger")),
    ("AdditionalLifeScaling", ("IntId", "ID")),
    ("BossLifeScalingPerLevel", ("LifeMultiplier",)),
    ("MinionType", ("Id",)), ("ActiveSkillType", ("Id",)), ("ActiveSkills", ("Id", "ActiveSkillTypes", "DisplayedName")),
    ("GrantedEffects", ("Id", "IsSupport", "ActiveSkill", "MinionType")),
    *ART_TABLES,
)
CHUNK = 24000  # characters of file names per reader call: a Windows command line holds 32767
# Own stats of the monsters here that change neither life, defences nor recovery, by what they are about.
OTHER = frozenset(k for group in (
    # drops, experience, league and map bookkeeping
    """base_sanctum_gold_piles base_sanctum_gold_to_drop additional_item_drop_slots_when_deleted_on_death drop_no_equipment item_drop_slots
    expedition_relic_mods_do_not_apply monster_beyond_portal_chance_+%_final monster_delay_item_drops_millis monster_do_not_fracture
    monster_dropped_item_quantity_+% monster_dropped_item_rarity_+% monster_gets_item_stats monster_grants_gambler_stock
    monster_map_key_of_at_least_same_tier_as_current_map_drop_chance_% monster_no_beyond_portal monster_no_drops monster_no_drops_or_experience
    monster_no_drops_when_not_deleted_on_death monster_slain_experience_+% monster_slain_flask_charges_granted_+% prevent_all_drop_slots_failing
    unique_monster_guarantee_50%_magic_items unique_monster_guarantee_one_rare monster_base_flask_charges_percent_of_monster_power
    cannot_have_affliction_mods i_am_boss_of_tier is_affliction_monster is_affliction_wild_boss is_breach_monster is_sanctum_boss
    is_sanctum_floor_boss is_tormented_spirit use_boss_incremental_stats monster_has_second_form hidden_monster_can_have_auras""",
    # more players in the area, which the client's text and names give to the enemy side
    """maximum_life_+%_final_per_additional_player maximum_energy_shield_+%_final_per_additional_player poise_threshold_+%_final_per_additional_player
    slow_potency_+%_final_per_additional_player monster_no_additional_player_scaling""",
    # looks, sound, turning, targeting and the AI
    """actor_scale_+%_limit arrow_projectile_variation corpse_cannot_be_destroyed corpse_destruction_vfx_do_not_persist display_monster_spike_nova_on_death_text
    base_hide_mini_life_bar hide_buff_visuals suppress_mod_stat_display suppress_phasing_visual shock_art_variation undead_description
    werebear_unique_art_variation werewolf_art_variation_from_unique wyvern_art_variation_from_unique melee_variation no_blood_on_death
    minions_have_chest_summon_indicator ignore_actor_scale_from_stats damage_hit_effect_index has_quadruped_head_control_while_turning
    quadruped_head_turn_duration_ms override_turn_duration_ms monster_aggro_radius_+% monster_inherent_stealth_detection_radius_+%_final stealth_+%
    untargetable_by_enemy_monster_ai untargetable_by_monster_ai minion_cannot_be_directed minion_does_not_equip_quiver ignore_target_checks_for_detach_dash
    check_for_targets_between_initiator_and_projectile_source cant_possess_this cannot_be_converted_or_dominated is_daemon is_double is_guillotine_trap
    is_hidden_monster is_tiki_totem is_bear_companion is_spectre_with_death_action dont_be_pushy how_stunning immune_to_cheats immune_vaal_lighting_warp
    actor_dies_on_push remain_shapeshifted_when_you_die is_skeleton_minion base_is_floating object_cannot_taunt_enemies""",
    # movement and range
    """attack_maximum_action_distance_+ base_movement_velocity_+% burst_shot_maximum_action_distance_+ cannot_perform_skills_while_moving
    enable_movement_skill_animation_skipping grenades_target_at_half_monster_height melee_range_+ melee_range_+_with_dagger melee_strike_bonus_attack_distance
    movement_speed_cannot_be_reduced_below_base movement_speed_penalty_+%_while_performing_action movement_velocity_+%_per_10_rampage_stacks movement_velocity_cap no_movement_speed phase_through_objects
    scale_melee_range_to_actor_scale spell_maximum_action_distance_+% stance_movement_speed_+%_final strafe_distance_+% unarmed_base_maximum_attack_distance
    use_melee_pattern_range melee_conditional_step_distance base_presence_radius melee_swing_not_scaled_by_area_modifiers projectiles_do_not_collide_with_you cannot_be_chained_from
    cannot_be_splashed_from""",
    # its own hits, skills, charges, weapons and costs
    """action_attack_or_cast_time_uses_animation_length active_skill_attack_speed_+%_final active_skill_base_physical_damage_%_to_convert_to_cold
    active_skill_bleeding_effect_+%_final active_skill_hit_damage_freeze_multiplier_+%_final active_skill_hit_damage_stun_multiplier_+%_final
    active_skill_physical_damage_+%_final active_skill_poison_effect_+%_final additional_insanity_effects_while_delirious all_damage_can_freeze
    all_damage_can_shock armour_break_physical_damage_%_dealt_as_armour_break attack_damage_final_permyriad_per_rage attack_speed_+%
    attacks_inflict_bleeding_on_hit base_chance_to_inflict_bleeding_% base_critical_hit_damage_bonus base_mana_does_not_exist base_maximum_mana
    base_number_of_totems_allowed base_number_of_traps_allowed base_number_of_weapon_sets base_pay_cost_over_start_of_skill_animation
    base_poison_duration_+% base_total_number_of_sigils_allowed base_weapon_swap_duration_ms bleed_on_hit_with_attacks_%
    chance_to_deal_triple_damage_%_per_brutal_charge crossbow_ammo_switch_time_ms damage_+% damage_+%_per_10_rampage_stacks damage_vs_tiki_totems_+%
    disable_default_attacker_monster_stats duplicant_spawn_delay_base_fixed_ms duplicant_spawn_delay_per_duplicant_fixed_ms
    elemental_ailment_magnitude_+% enable_weapon_sets from_code_active_skill_area_of_effect_+%_final gain_x_rage_when_hit global_always_hit
    global_item_attribute_requirements_+% global_maim_on_hit global_poison_on_hit ignore_gem_level_requirement ignore_shapeshift_talisman_requirement
    ignore_skill_weapon_restrictions ignore_top_gem_level_requirement keystone_hollow_palm_technique maim_on_hit_% main_hand_weapon_accuracy_rating
    mana_regeneration_rate_per_minute_% max_azurite_debuff_stacks max_charged_attack_stacks max_fire_beam_stacks max_frost_nova_stacks max_fuse_arrow_orbs
    max_rampage_stacks max_steel_ammo max_talisman_degen_stacks max_viper_strike_orbs maximum_blood_scythe_charges maximum_rage maximum_righteous_charges
    base_dexterity base_intelligence cannot_gain_charges max_endurance_charges max_frenzy_charges max_power_charges melee_defer_damage_prediction melee_hit_damage_stun_multiplier_+%_final_from_ot no_cost
    no_mana_cost base_no_life_cost non_skill_base_all_damage_%_to_gain_as_chaos non_skill_base_all_damage_%_to_gain_as_cold
    non_skill_base_all_damage_%_to_gain_as_lightning non_skill_base_all_damage_%_to_gain_as_random_element
    non_skill_base_physical_damage_%_to_convert_to_lightning object_inherent_melee_hit_stun_duration_+%_final physical_damage_+%
    physical_hit_damage_stun_multiplier_+%_final_from_ot pvp_shield_damage_+%_final shock_effect_+% unarmed_base_attack_duration_ms
    unarmed_base_critical_strike_chance unarmed_off_hand_weapon_type usable_while_shapeshifted uses_no_mana uses_owners_skill_gems level""",
    # stun, ailments and debuffs on it, which the survival of a minion does not have, and what a hit without them gives nothing for
    """action_speed_-% action_speed_cannot_be_reduced_below_base avoid_all_elemental_status_% base_cannot_be_chilled base_cannot_be_electrocuted
    base_cannot_be_frozen base_cannot_be_pinned base_cannot_be_stunned base_heavy_stun_duration_ms bleeding_moving_damage_%_of_base_override
    cannot_be_afflicted cannot_be_heavy_stunned cannot_be_knocked_back cannot_be_poisoned cannot_be_stunned_by_blocked_hits
    cannot_be_stunned_for_ms_after_stun_finished cannot_be_stunned_while_stunned immune_to_auras_from_other_entities immune_to_auras_from_other_teams
    immune_to_bleeding immune_to_curses immune_to_status_ailments immune_to_wither never_flinch poise_decay_%_per_second poise_decay_delay_ms
    stun_base_duration_override_ms stun_duration_on_self_+% stun_threshold_+%_final_from_ot stun_threshold_+%_per_brutal_charge
    base_cannot_be_leeched_from elemental_reflect_damage_taken_+% physical_reflect_damage_taken_+%""",
    # counted per charge or stack a minion does not get on its own
    """base_max_fortification damage_taken_when_hit_+%_final_per_fortification elemental_damage_taken_goes_to_energy_shield_over_4_seconds_%_per_absorption_charge
    ghost_dance_max_stacks""",
    # directions of a block, and Energy Shield recharge, which the score of a minion leaves out (docs/specs/minion-score.md)
    """base_block_angle_degrees skill_can_be_active_blocked_from_all_directions energy_shield_recharge_rate_per_minute_% cannot_recharge_energy_shield
    no_energy_shield_recharge_or_regeneration"""
) for k in group.split())


def _ot_chain(text):
    """(files it extends, its own Stats) of an .ot file. The object reads `set_x` as x."""
    text = text.replace("\r", "")
    stats = {}
    block = re.search(r"^Stats\s*\n\{(.*?)^\}", text, re.M | re.S)
    for line in (block[1].split("\n") if block else ()):
        m = re.match(r"\s*(\S+)\s*=\s*(\S+)", line.split("//")[0])
        if m:
            value = 1 if m[2] == "true" else 0 if m[2] == "false" else m[2]
            stats[m[1].removeprefix("set_")] = int(value) if re.fullmatch(r"-?\d+", str(value)) else str(value)
    return [f"{p.lower()}.ot" for p in re.findall(r'^extends "([^"]+)"', text, re.M) if p != "nothing"], stats


def ot_stats(files, path, seen=()):
    """The Stats of an .ot file over those of the files it extends; None when the client has no such file."""
    if files.get(path) is None:
        return None
    parents, own = files[path]
    out = {}
    for p in parents:
        if p not in seen + (path,):
            out.update(ot_stats(files, p, seen + (path,)) or {})
    return {**out, **own}


def read_ot(read, paths):
    """{path: `_ot_chain`} of the files and of all they extend. read: paths -> {path: text or None}."""
    files, todo = {}, sorted(set(paths))
    while todo:
        chunk, size = [], 0
        while todo and size + len(todo[0]) < CHUNK:
            size += len(todo[0]) + 1
            chunk.append(todo.pop(0))
        for path, text in read(chunk).items():
            files[path] = None if text is None else _ot_chain(text)
        if not todo:
            todo = sorted({p for f in files.values() if f for p in f[0]} - set(files))
    return files


def _mod_stats(row, stats):
    values = [(stats[row[f"Stat{n}"]], _one(row[f"Stat{n}Value"])) for n in range(1, STAT_SLOTS + 1) if row[f"Stat{n}"] is not None]
    return [(k, v[0] if isinstance(v, list) and v[0] == v[1] else v) for k, v in values]  # a range of one value is the value


def _kept(own, scaling):
    """The own stats that can matter, sorted; a scaling index whose table changes nothing is none."""
    return [[k, v] for k, v in sorted(own.items())
            if k not in OTHER and not (k == SCALING and not isinstance(v, list) and v in scaling)]


def _object(row, files):
    """The path of the monster's object file: the base one, or that of its own id when the client has no base file."""
    base, own = (row[c].lower() + ".ot" for c in ("BaseMonsterTypeIndex", "Id"))
    return own if files.get(base) is None else base


def _type(t, row):
    """[armour, evasion, Energy Shield from life, damage spread, damage ignores attack speed, resistance rows] of a MonsterTypes row."""
    m = t["MonsterTypes"][row]
    return [m["Armour"], m["Evasion"], m["EnergyShieldFromLife"], m["DamageSpread"], int(m["BaseDamageIgnoresAttackSpeed"]), list(m["MonsterResistances"])]


def build(t, files):
    """The snapshot body of the tables and the .ot files (`read_ot`)."""
    stats, rows = [r["Id"] for r in t["Stats"]], t["MonsterVarieties"]
    categories = [r["Name"] for r in t["MonsterCategories"]]
    if not set(CATEGORIES) <= set(categories):
        raise ValueError("MonsterCategories lacks one of " + ", ".join(CATEGORIES))
    # An index with no row names no table; the boss table is read and must hold no percent.
    boss = {r["IntId"] for r in t["AdditionalLifeScaling"] if r["ID"] == "BossLifeScalingPerLevel"} \
        if not any(r["LifeMultiplier"] for r in t["BossLifeScalingPerLevel"]) else set()
    named = {r["IntId"] for r in t["AdditionalLifeScaling"]}
    scaling = boss | (set(range(256)) - named)
    base = ot_stats(files, BASE)
    if base is None:
        raise ValueError(f"{BASE} not found in the client")
    types, owns, monsters, missing, stances = {}, {}, [], [], []
    for i in wanted(t):
        r = rows[i]
        own = ot_stats(files, _object(r, files))
        if own is not None:
            own = {k: v for k, v in own.items() if base.get(k) != v}
            if any(r[c] for c in EMPTY_COLUMNS):
                raise ValueError(f"{r['Id']}: a modifier of one part of the campaign, which nothing reads")
            for m in [m for c in MOD_COLUMNS for m in r[c]]:
                for stat, value in _mod_stats(t["Mods"][m], stats):
                    own[stat] = own[stat] + value if isinstance(own.get(stat), int) and isinstance(value, int) else value
        if own is None:
            missing.append(r["Id"].removeprefix(ROOT_ID))
            continue
        kept = _kept(own, scaling)
        changed = sorted({k for m in r[STANCES] for k, _ in _kept(dict(_mod_stats(t["Mods"][m], stats)), scaling)})
        if changed:
            stances.append([r["Id"].removeprefix(ROOT_ID), changed])
        key = content_hash(kept)
        owns.setdefault(key, (len(owns), kept))
        kind = json.dumps(_type(t, r["MonsterType"]))
        types.setdefault(kind, len(types))
        category = None if r["MonsterCategory"] is None else categories[r["MonsterCategory"]]
        monsters.append([r["Id"].removeprefix(ROOT_ID), types[kind], r["LifeMultiplier"], r["DamageMultiplier"], r["AttackSpeed"],
                         round(r["AttackCrit"], 6), CATEGORIES.index(category) if category in CATEGORIES else None, owns[key][0], int(not r["NotSpectre"])])
    vid = lambda i: rows[i]["Id"].removeprefix(ROOT_ID)  # noqa: E731
    free = {i for i, r in enumerate(rows) if not r["NotSpectre"]}
    mods = {m["Id"]: [[k, v] for k, v in _mod_stats(m, stats)] for m in t["Mods"] if m["Id"].startswith(MOD_PREFIX)}
    return {"schema": SCHEMA, "types": [json.loads(k) for k in types],
            "resistance_columns": list(monster_resistances.COLUMNS), "resistances": [monster_resistances.snapshot_row(r) for r in t["MonsterResistances"]],
            "no_object_file": missing, "stances": stances, "own": [kept for _, kept in owns.values()], "monsters": monsters,
            "spectre_overrides": [[vid(r["Monster"]), vid(r["Spectre"])] for r in t["SpectreOverrides"]
                                  if r["Spectre"] in free and r["Monster"] is not None and r["Spectre"] != r["Monster"]],
            "totem_defenders": [[vid(r["Monster"]), r["_col1"]] for r in t["TotemDefenderVarieties"]],
            "dead_ringers": {r["Name"]: vid(r["DeadRinger"]) for r in t["Characters"] if r["DeadRinger"] is not None},
            "kept_mods": mods}


def wanted(t):
    """The MonsterVarieties rows of the snapshot: every monster that can be a minion, and those of the skills that name theirs."""
    rows = t["MonsterVarieties"]
    chosen = {i for i, r in enumerate(rows) if not r["NotSpectre"] or VARIETY_MARK in r["Id"]}
    chosen |= {r["DeadRinger"] for r in t["Characters"] if r["DeadRinger"] is not None} | {r["Monster"] for r in t["TotemDefenderVarieties"]}
    return sorted(chosen | set(linked_varieties(t).values()))


def capture(install, tools):
    steam, versions, digest, raw = read_files(install, tools, (), TABLES)
    t = raw["tables"]
    seen = {}

    def read(paths):
        got = read_files(install, tools, paths)
        if got[0] != steam:
            raise ValueError("Steam installation changed during extraction")
        seen.update({p: got[3]["files"].get(p) for p in paths})
        return got[3]["contents"]

    rows = [t["MonsterVarieties"][i] for i in wanted(t)]
    files = read_ot(read, [BASE, *(r["BaseMonsterTypeIndex"].lower() + ".ot" for r in rows)])
    files = {**read_ot(read, [p for p in (_object(r, files) for r in rows) if p not in files]), **files}
    return {**build(t, files), "sources": {"steam_build": steam, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                                           "bundles": raw["bundles"], "object_files": [len(files), content_hash(seen)]}}


@dataclass(frozen=True)
class Monsters:
    varieties: dict  # id -> `minion_stats.Variety`; `effects` is empty: their skills are not in the snapshot
    own: dict  # id -> ((stat, value), ...) of its own that `OTHER` does not name
    categories: dict  # id -> "Beast", "Undead" or None
    free: frozenset  # ids the client lets be a minion of a skill that binds or captures one
    spectre_overrides: dict
    totem_defenders: dict  # id -> weight
    dead_ringers: dict  # class name -> id
    kept_mods: dict  # modifier id -> ((stat, value), ...)
    stances: dict  # id -> own stats that a stance changes

    def choices(self, skill):
        """The monsters a summon skill (`minion_stats.Skill`) can have when the client names none for it; () when it does or no rule is known."""
        kind = skill.minion_type
        if kind == "SpectreMinion":
            return tuple(sorted(self.free))
        if kind in ("BeastCompanion", "UndeadCompanion"):
            return tuple(sorted(k for k in self.free if self.categories[k] == ("Beast" if kind == "BeastCompanion" else "Undead")))
        if kind == "DeadRinger":
            return tuple(sorted(set(self.dead_ringers.values())))
        if "skill_triggered_when_summoning_totem" in skill.implicit and "CreatesMinion" in skill.types:
            return tuple(sorted(self.totem_defenders))
        return ()

    def keeps_mods(self, skill):
        """Whether the skill's minion keeps modifiers of the rare monster it was."""
        return skill.minion_type in ("BeastCompanion", "UndeadCompanion")

    def extend(self, data):
        """`data` with these monsters beside its own varieties, which win."""
        return replace(data, varieties={**self.varieties, **data.varieties})


def load(snapshot, digest):
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest:
        raise ValueError("invalid or stale minion monsters snapshot")
    varieties, own, categories, free = {}, {}, {}, set()
    resistances = [monster_resistances.cells([snapshot["resistances"][x] for x in kind[5]]) for kind in snapshot["types"]]
    for tail, ti, life, damage, ms, crit, category, o, usable in snapshot["monsters"]:
        armour, evasion, shield, spread, ignores, _ = snapshot["types"][ti]
        key = ROOT_ID + tail if not tail.startswith("Metadata/") else tail
        varieties[key] = Variety(key, tail.rsplit("/", 1)[-1], life, damage, ms, (), armour, evasion, shield, spread, bool(ignores), resistances[ti], crit, ())
        own[key] = tuple((k, tuple(v) if isinstance(v, list) else v) for k, v in snapshot["own"][o])
        categories[key] = None if category is None else CATEGORIES[category]
        if usable:
            free.add(key)
    full = lambda tail: ROOT_ID + tail  # noqa: E731
    return Monsters(varieties, own, categories, frozenset(free), {full(a): full(b) for a, b in snapshot["spectre_overrides"]},
                    {full(a): w for a, w in snapshot["totem_defenders"]}, {c: full(v) for c, v in snapshot["dead_ringers"].items()},
                    {k: tuple((a, tuple(b) if isinstance(b, list) else b) for a, b in v) for k, v in snapshot["kept_mods"].items()},
                    {full(k): tuple(v) for k, v in snapshot["stances"]})


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snapshot, separators=(",", ":"), sort_keys=True), encoding="utf-8", newline="\n")
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
