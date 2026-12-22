"""Build scripts/stat_status.json (#377) from the dump and an executable scan, and check that each entry's evidence holds.

    python scripts/stat_status_build.py --scan scan.json [--collection collection.json]

`scan.json` comes from scripts/stat_status_scan.py run on the ids of `--list`. The decisions are the lists below, each made from
the stat description, the dump table that references the stat or the reader functions in the executable. A stat whose only
support is its name stays out, and so does any stat with a combat effect. With --collection (a coverage_map.py cache) it also
writes docs/evidence/STAT-CLASSIFICATION/open.json: the stats of the four families that are still not classified.
"""
import argparse
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "pob2-optimizer"))
OUT = ROOT / "scripts" / "stat_status.json"
OPEN = ROOT / "docs" / "evidence" / "STAT-CLASSIFICATION" / "open.json"
BUILD = "27491293"
FAMILIES = ("light, visuals and other utility", "other", "skill-specific parameters", "map, atlas and league content")
# virtual_light_radius_+% readers that turn light radius into a combat number, each behind a converter stat of its own
LIGHT_CONVERTERS = {
    "0x26aec40": "light_radius_additive_modifiers_apply_to_damage", "0x2709410": "light_radius_increases_apply_to_accuracy",
    "0x2734870": "light_radius_increases_apply_to_area_of_effect, light_radius_additive_modifiers_apply_to_area_%_value",
    "0x2735bf0": "additive_modifiers_to_light_radius_also_apply_to_area_of_effect",
    "0x2787980": "additive_modifiers_to_light_radius_also_apply_to_ignite_magnitude"}

# tables that carry a claim; a reference from any other table is not evidence
VISUAL_TABLES = ("ItemisedVisualEffect", "SkillArtVariations", "DamageWhenHitEffects", "PreloadFromStats",
                 "GameObjectTasksFromStats", "GroundEffectTypes")
PANEL_TABLES = ("CharacterPanelStats",)
# the reader functions that were read for each stat that rests on the executable; other loads of the index are not evidence
READERS = {
    "light_radius_+%": ("0x2732d90",),
    "charge_elder_art_variation": ("0x282d780", "0x282da80", "0x282dee0"),
    "frenzy_charge_blood_coated_art_variation": ("0x282da80",), "frenzy_charge_blood_dance_art_variation": ("0x282da80",),
    "power_charge_redflare_conduit_art_variation": ("0x282dee0",),
    "unique_kingsguard_endurance_art_variation": ("0x282d780",), "unique_oros_sacrifice_frenzy_art_variation": ("0x282da80",),
    "power_siphon_unique_elemental_art_variation": ("0x2822c60",), "unique_arm_of_saresh_zombie_art_variation": ("0x276dfd0",),
    "parry_skill_art_variation_from_item": ("0x27f3190",), "werebear_unique_art_variation": ("0x2822d10", "0x2827f70"),
    "werewolf_art_variation_from_unique": ("0x2828010", "0x28280b0", "0x2828bf0"),
    "use_thunderfist_art_variation": ("0x27f2f50", "0x27f3010"), "broken_armour_consume_art_variation": ("0x27de390",),
    "impale_art_variation": ("0x27de660",), "impale_visuals_are_ice": ("0x27de660",),
    "support_pin_spell_pinned_art_variation": ("0x27dd3f0",), "support_scouring_flame_ignite_art_variation": ("0x27dd570",),
    "has_gloomform_visuals": ("0x2822920",),
    "visual_hit_effect_physical_is_blood": ("0x230ca50",), "visual_hit_effect_physical_is_wind": ("0x230ca50",),
    "play_debeons_dirge_sounds": ("0x194f30",), "play_tempestuous_steel_sounds": ("0x194f30",),
    "sound_on_kill_wolf_call": ("0x194f30",), "sound_on_rare_kill_ice_whisper": ("0x194f30",),
    "play_jack_the_axe_sounds": ("0x193860",), "use_goddess_player_audio": ("0x193860",),
    "cannon_ball_footsteps": ("0x18fdc10",), "footstep_effect_variation": ("0x2315e90",),
    "bluetongue_sword_glows_blue": ("0x18fdc10",), "redbeak_sword_glows_red": ("0x18fdc10",),
    "muzzle_flash_animation_index": ("0x1d004a0",), "local_off_hand_visual_identity_override_hash": ("0x2b86dd0",),
}
INDEX = Path(os.environ.get("LOCALAPPDATA", ".")) / "pob2-exe-analysis" / BUILD / "index" / "stat_index.sqlite"

# (reason, evidence kinds that must hold, what the readers do, stats)
GROUPS = [
    ("light radius: lighting only. It reaches a combat number only through a separate converter stat, which stays missing",
     ("description",), "",
     ["light_radius_+%", "local_unique_flask_light_radius_+%_while_healing", "support_tangmazu_light_radius_+%",
      "light_radius_scales_with_energy_shield"]),
    ("loot: rarity, quantity, gold, drops and fishing change what drops, not the character. Converters of rarity or quantity "
     "into damage or life are separate stats and stay missing", ("description",), "",
     ["base_item_found_rarity_+%", "cannot_increase_quantity_of_dropped_items", "cannot_increase_rarity_of_dropped_items",
      "killed_monster_dropped_item_quantity_+%_when_frozen", "killed_monster_dropped_item_rarity_+%_on_crit",
      "killed_monster_dropped_item_rarity_+%_when_frozen", "killed_monster_dropped_item_rarity_+%_when_shocked",
      "item_found_quantity_+%_if_wearing_a_magic_item", "item_found_quantity_+%_per_chest_opened_recently",
      "item_found_quantity_+%_when_on_low_life", "item_found_rarity_+%_if_wearing_a_normal_item",
      "item_found_rarity_+%_when_on_low_life", "item_found_rarity_+1%_per_X_rampage_stacks",
      "local_item_found_rarity_+%_per_rune_or_soul_core", "local_unique_flask_item_quantity_+%_while_healing",
      "local_unique_flask_item_rarity_+%_while_healing", "magic_monster_dropped_item_rarity_+%",
      "normal_monster_dropped_item_quantity_+%", "quantity_of_items_dropped_by_maimed_enemies_+%",
      "rarity_of_items_dropped_by_maimed_enemies_+%", "unique_body_armour_item_rarity_only_+%",
      "unique_gloves_item_rarity_only_+%", "local_display_aura_allies_have_increased_item_rarity_+%",
      "local_display_item_found_rarity_+%_for_you_and_nearby_allies", "gold_+%_from_enemies",
      "additional_scroll_of_wisdom_drop_chance_%", "magic_items_drop_identified", "item_drops_on_death",
      "chance_for_double_items_from_heist_chests_%", "fish_quantity_+%", "fish_rarity_+%", "fishing_hook_type",
      "fishing_line_strength_+%", "fishing_lure_type", "fishing_pool_consumption_+%", "fishing_range_+%",
      "titan_expanded_main_inventory"]),
    ("map and league content: which content an area holds or what it pays, not a number of the character. Monster life, damage "
     "and power stay missing", ("description",), "",
     ["map_breach_rules", "map_contains_additional_breaches", "map_cowards_trial_extra_ghosts",
      "map_cowards_trial_extra_oriath_citizens", "map_cowards_trial_extra_phantasms", "map_cowards_trial_extra_raging_spirits",
      "map_cowards_trial_extra_rhoas", "map_cowards_trial_extra_skeleton_cannons", "map_cowards_trial_extra_zombies",
      "display_cowards_trial_waves_of_monsters", "display_cowards_trial_waves_of_undead_monsters", "map_desert_biome",
      "map_forest_biome", "map_grass_biome", "map_mountain_biome", "map_swamp_biome", "map_water_biome",
      "map_num_extra_blights_", "map_num_extra_invasion_bosses", "map_num_extra_stone_circles", "map_spawn_extra_exiles",
      "map_spawn_bestiary_encounters", "map_boss_surrounded_by_tormented_spirits",
      "map_harbinger_portal_drops_additional_fragments", "map_heist_contract_additional_reveals_granted",
      "map_heist_contract_chest_no_rewards_%_chance", "map_heist_contract_npc_items_cannot_drop",
      "map_heist_contract_primary_target_value_+%_final", "map_item_drop_quantity_+%", "map_chance_to_not_consume_sextant_use_%",
      "map_doesnt_consume_sextant_use", "heist_contract_lockdown_timer_+%", "display_heist_contract_lockdown_timer_+%"]),
    ("quality wording flag: a description lists it beside the stat that carries the number, to choose the quality line",
     ("description",), "",
     ["quality_display_active_skill_base_area_of_effect_radius_is_gem",
      "quality_display_active_skill_base_secondary_area_of_effect_radius_is_gem",
      "quality_display_active_skill_ground_effect_radius_+%_final_per_second_max_is_gem",
      "quality_display_active_skill_pins_as_though_dealt_damage_+%_final_is_gem",
      "quality_display_base_number_of_projectiles_is_gem", "quality_display_base_skill_effect_duration_is_gem",
      "quality_display_earthshatter_is_gem", "quality_display_ember_fusilade_is_gem",
      "quality_display_exsanguinate_beam_targets_is_gem", "quality_display_lightning_arrow_is_gem",
      "quality_display_sandstorm_swipe_is_gem", "quality_display_shield_wall_is_gem", "quality_display_spear_puncture_is_gem",
      "quality_display_supercharged_slam_is_gem", "quality_display_tornado_shot_is_gem"]),
    ("skill panel flag: a description lists it beside the stat that carries the number", ("description",), "",
     ["display_statset_hide_usage_stats", "frozen_locus_crystal_display_stat", "shield_wall_segment_display_stat"]),
    ("skill panel flag: its description entry is marked as having no text", ("description",), "",
     ["display_generic_ongoing_trigger_hide_energy_stats", "dps_display_statset_index"]),
    ("skill panel flag: the character panel table lists it to pick the rows shown", ("table",), "",
     ["quality_hide_display_character_panel"]),
    ("cosmetic line: the text names a look or a glow and nothing else", ("description",), "",
     ["extra_gore", "unique_loris_lantern_golden_light", "celestial_footprints_from_item", "silver_footprints_from_item",
      "glows_in_area_with_unique_fish"]),
    ("art choice: a dump table maps the stat to visual assets", ("table",), "",
     ["discipline_art_variation", "exposure_art_variation", "ground_oil_art_variation", "disable_visual_hit_effect",
      "visual_hit_effect_stone_of_lazhwar_on_block", "unique_vaal_werewolf_effects_visuals", "ground_blood_art_variation",
      "monster_projectile_variation", "base_pinned_art_variation", "visual_use_power_charges_elemental_epk"]),
    ("art choice", ("executable",), "the readers choose a charge effect from the art variation and cosmetic-item stats",
     ["charge_elder_art_variation", "frenzy_charge_blood_coated_art_variation", "frenzy_charge_blood_dance_art_variation",
      "power_charge_redflare_conduit_art_variation", "unique_kingsguard_endurance_art_variation",
      "unique_oros_sacrifice_frenzy_art_variation"]),
    ("art choice", ("executable",), "the reader picks an art variation beside skill_art_variation or the cosmetic override",
     ["power_siphon_unique_elemental_art_variation", "unique_arm_of_saresh_zombie_art_variation",
      "parry_skill_art_variation_from_item", "werebear_unique_art_variation", "werewolf_art_variation_from_unique",
      "use_thunderfist_art_variation", "broken_armour_consume_art_variation", "impale_art_variation", "impale_visuals_are_ice",
      "support_pin_spell_pinned_art_variation", "support_scouring_flame_ignite_art_variation", "has_gloomform_visuals"]),
    ("hit effect look", ("executable",), "the reader picks the hit effect colour or material among the visual_hit_effect stats",
     ["visual_hit_effect_physical_is_blood", "visual_hit_effect_physical_is_wind"]),
    ("sound", ("executable",), "the reader plays audio: it holds sound paths or sound event names, or picks a talking item's voice",
     ["play_debeons_dirge_sounds", "play_jack_the_axe_sounds", "play_tempestuous_steel_sounds", "sound_on_kill_wolf_call",
      "sound_on_rare_kill_ice_whisper", "use_goddess_player_audio"]),
    ("visual effect", ("executable",), "the reader updates a model or effect: footprints, weapon glow, buff visual, projectile art",
     ["cannon_ball_footsteps", "footstep_effect_variation", "bluetongue_sword_glows_blue", "redbeak_sword_glows_red",
      "muzzle_flash_animation_index"]),
    ("item look", ("executable",), "the reader loads ItemVisualIdentity",
     ["local_off_hand_visual_identity_override_hash"]),
]


def descriptions(dump):
    """{stat: ["file:line", ...]} of the stat description entries that list the stat (pointers, never the text)."""
    out = {}
    with open(dump / "descriptions.jsonl", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            for s in e.get("stats", []):
                out.setdefault(s, []).append(f"{e['file'].removeprefix('data/statdescriptions/')}:{e['line']}")
    return out


def confirmed(stat, rvas):
    """With the stat index (#374) present, each recorded reader must be one of its `refs` for the stat."""
    if not INDEX.is_file():
        return []
    db = sqlite3.connect(f"file:{INDEX.as_posix()}?mode=ro", uri=True)
    funcs = {f for f, in db.execute("select r.func from refs r join stats s on s.idx = r.stat where s.id = ?", (stat,))}
    return [r for r in rvas if int(r, 16) not in funcs]


def build(scan, desc):
    out, bad = {}, []
    for reason, kinds, readers, stats in GROUPS:
        for stat in stats:
            found = scan[stat]
            getters = sorted({u["function"] for u in found["exe"] if u["getter"]})
            names = PANEL_TABLES if stat == "quality_hide_display_character_panel" else VISUAL_TABLES if "table" in kinds else ()
            tables = sorted(t for t in found["tables"] if t.split(".")[0] in names)
            evidence = []
            if stat in desc:
                evidence.append({"kind": "description", "ref": desc[stat][:3], "entries": len(desc[stat])})
            if tables:
                evidence.append({"kind": "table", "ref": tables})
            used = list(READERS.get(stat, ()))
            absent = [r for r in used if r not in getters] + confirmed(stat, used)
            if absent:
                bad.append(f"{stat}: readers {absent} do not load it")
            if used:
                ev = {"kind": "executable", "ref": used}
                if readers:
                    ev["note"] = readers
                if stat == "light_radius_+%":
                    ev["note"] = ("builds virtual_light_radius_+%; its combat readers are gated: "
                                  + "; ".join(f"{k} by {v}" for k, v in LIGHT_CONVERTERS.items()))
                evidence.append(ev)
            missing = [k for k in kinds if not any(e["kind"] == k for e in evidence)]
            if missing:
                bad.append(f"{stat}: no {', '.join(missing)} evidence")
            if stat in out:
                bad.append(f"{stat}: listed twice")
            out[stat] = {"status": "non_scoring", "reason": reason, "evidence": evidence,
                         "search": {"index": found["index"], "exe_mov_edx_functions": len(getters),
                                    "exe_other_immediates": sum(not u["getter"] for u in found["exe"])}}
    if bad:
        raise ValueError("; ".join(bad))
    return out


# unclassified stats that are not clearly a combat effect: item crafting and legality, tree allocation, looks without proof,
# targeting and animation flags whose readers were read and did not settle them
UNDECIDED = re.compile(
    r"prefix|suffix|warping_rune|reforged|item_can|can_also_roll|essence_(abyss|grants)|crafted|instilled|mods_allowed|art_variation|"
    r"visual|_display_stat_rune|sound|footsteps|glow|actor_scale|used_by_|stat_set|statset|_is_ignored_by|_show_|dynamic_namelock|"
    r"face_target|animation|precise_cursor|contact_offset|head_control|pathfind|console_|is_spider|insanity|demigods|wisdom|"
    r"inventory|monster_categories|radiance|_hash|fish|map_heist_npc|sextant|map_extra_content|rogue|conquerors_power|chest_drop|"
    r"sentinel_tag|item_destroyed|item_tag|is_survival_jewel|zana|synthesis|head_hunt|obliterated|lioneyes|grand_design|ancient_order")
# without a description, only a name that states a combat quantity counts as combat
QUANTITY = re.compile(r"maximum|max_|_max|number_of|limit|damage|resist|energy_shield|life|mana|stages|duration|speed|chance|_\+%|"
                      r"keystone|attribute|added_|cannot_|recover|flicker|projectile|fissure|charge")


def open_stats(collection, classified, desc, scan):
    """{family: {bucket: [stat]}} of the unclassified, unmodeled stats of the four families. `combat` is to be assigned."""
    import coverage_map as cm
    units = cm.analyse(json.loads(collection.read_text(encoding="utf-8")))["units"]
    out = {f: {"combat": set(), "undecided": set()} for f in FAMILIES}
    for u in units:
        s = u["stat"]
        if u["family"] not in out or s in classified or u["status"] in ("modeled", "modeled_declared"):
            continue
        read = any(x["getter"] for x in scan.get(s, {}).get("exe", ()))
        combat = not UNDECIDED.search(s) and (s in desc or (read and QUANTITY.search(s)))
        out[u["family"]]["combat" if combat else "undecided"].add(s)
    return {f: {k: sorted(v) for k, v in b.items()} for f, b in out.items()}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--scan", type=Path, help="scripts/stat_status_scan.py output")
    ap.add_argument("--dump", type=Path, default=Path(os.environ.get("LOCALAPPDATA", ".")) / "pob2-client-dump" / BUILD)
    ap.add_argument("--collection", type=Path, help="coverage_map.py cache, to write open.json")
    ap.add_argument("--list", action="store_true", help="print the classified stat ids (the scan input)")
    args = ap.parse_args(argv)
    if args.list:
        print("\n".join(sorted(s for g in GROUPS for s in g[3])))
        return
    scan = json.loads(args.scan.read_text(encoding="utf-8"))["stats"]
    desc = descriptions(args.dump)
    stats = build(scan, desc)
    OUT.write_text(json.dumps({"build": BUILD, "stats": stats}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(len(stats), "stats classified")
    if args.collection:
        OPEN.parent.mkdir(parents=True, exist_ok=True)
        OPEN.write_text(json.dumps(open_stats(args.collection, stats, desc, scan), indent=1, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
