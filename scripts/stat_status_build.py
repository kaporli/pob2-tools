"""Build scripts/stat_status.json (#377) from the dump and an executable scan, and check that each entry's evidence holds.

    python scripts/stat_status_build.py --scan scan.json [--collection collection.json]

`scan.json` comes from scripts/stat_status_scan.py run on the ids of `--list`. The decisions are the lists below, each made from
the stat description, the dump table that references the stat or the reader functions in the executable. A stat whose only
support is its name stays out, and so does any stat with a combat effect. It then runs
stat_status_walk.py (needs the stat index). With --collection (a coverage_map.py cache) it also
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
BUILD = "27615557"
FAMILIES = ("light, visuals and other utility", "other", "skill-specific parameters", "map, atlas and league content")
# Converters the stat index cannot show as a registration input: each function reads the combined stat beside a converter stat.
# {name: ((function, (converter stats)), ...)}
CONVERTERS = {
    "light radius": (("0x271d920", ("light_radius_increases_apply_to_accuracy",)),
                     ("0x26c3180", ("light_radius_additive_modifiers_apply_to_damage",)),
                     ("0x2748f60", ("light_radius_increases_apply_to_area_of_effect",
                                    "light_radius_additive_modifiers_apply_to_area_%_value")),
                     ("0x274a280", ("additive_modifiers_to_light_radius_also_apply_to_area_of_effect",)),
                     ("0x279c0d0", ("additive_modifiers_to_light_radius_also_apply_to_ignite_magnitude",))),
    "item rarity": (("0x2659810", ("maximum_life_per_2%_increased_item_found_rarity",)),),
    "item quantity": (("0x26c4640", ("damage_+%_per_1%_increased_item_found_quantity",)),),
}
FED = {"light radius": ("virtual_light_radius_+%",), "item rarity": ("item_found_rarity_+%",),
       "item quantity": ("item_found_quantity_+%",)}
# Stats that were looked at and stay open: (reason, converter or None, evidence kind, references, stats)
KEPT_OPEN = [
    ("feeds virtual_light_radius_+%, which calculations turn into accuracy, damage, area or ignite magnitude through converter stats",
     "light radius", "executable", None, ["light_radius_+%"]),
    ("feeds item_found_rarity_+%, half of which maximum_life_per_2%_increased_item_found_rarity turns into life", "item rarity",
     "executable", None,
     ["base_item_found_rarity_+%", "cannot_increase_rarity_of_dropped_items", "item_found_rarity_+%_if_wearing_a_normal_item",
      "item_found_rarity_+%_when_on_low_life", "item_found_rarity_+1%_per_X_rampage_stacks",
      "unique_body_armour_item_rarity_only_+%", "unique_gloves_item_rarity_only_+%"]),
    ("feeds item_found_quantity_+%, which damage_+%_per_1%_increased_item_found_quantity turns into damage", "item quantity",
     "executable", None,
     ["cannot_increase_quantity_of_dropped_items", "item_found_quantity_+%_if_wearing_a_magic_item",
      "item_found_quantity_+%_per_chest_opened_recently", "item_found_quantity_+%_when_on_low_life"]),
    ("0x2b505a0 puts it in the flask's buff, so it raises the character's rarity, which a converter turns into life", "item rarity",
     "executable", ("0x2b505a0",), ["local_unique_flask_item_rarity_+%_while_healing"]),
    ("0x2b505a0 puts it in the flask's buff, so it raises the character's quantity, which a converter turns into damage",
     "item quantity", "executable", ("0x2b505a0",), ["local_unique_flask_item_quantity_+%_while_healing"]),
    ("0x2b505a0 puts it in the flask's buff, so it raises the character's light radius, which converters turn into combat numbers",
     "light radius", "executable", ("0x2b505a0",), ["local_unique_flask_light_radius_+%_while_healing"]),
    ("not shown to feed virtual_light_radius_+% (no registration in the stat index); it is the same quantity, which converters "
     "read, so it stays open", "light radius", "description", None,
     ["support_tangmazu_light_radius_+%", "light_radius_scales_with_energy_shield"]),
    ("not shown to feed item_found_rarity_+% (no reader in the stat index); it is the same quantity, which a converter reads, "
     "so it stays open", "item rarity", "description", None,
     ["local_item_found_rarity_+%_per_rune_or_soul_core", "local_display_item_found_rarity_+%_for_you_and_nearby_allies"]),
    ("no reference in the stat index and no load of its index in the scan; its description entries have no text", None,
     "description", None, ["display_generic_ongoing_trigger_hide_energy_stats"]),
    ("death handling (0x19c9b10) sets a flag from it; whether the body is destroyed is not established. Its description says "
     "only extra gore, and it is the one stat of mod UniqueDestroyEnemiesOnKillingBlow1", None, "executable", ("0x19c9b10",),
     ["extra_gore"]),
]

# No reader in the stat index, no description entry with a text, and a rule the values in the data imply but nothing states:
# the server applies it. A stat whose name is a look or a panel flag is not here (a name alone is not evidence either way).
SERVER_SIDE = [
    "active_skill_on_start_gain_pushiness_+", "chest_drop_reliquary_items", "feast_of_entropy_surge", "item_destroyed_on_death",
    "map_extra_content_weighting", "map_ignore_rogue_exile_rarity_bias", "rathpith_surge",
]
# the client's own names (popups, buffs, skills): a stat id that holds one is searched by that name too
NAME_TABLES = (("KeywordPopups", "Term"), ("BuffDefinitions", "Name"), ("ActiveSkills", "DisplayedName"))
# single words too common to name a mechanic
NOT_A_NAME = {"skill", "unique", "damage", "life", "mana", "power", "monster", "enemy", "item", "map", "chest", "ground", "active", "local",
              "maximum", "explosion", "gain", "drop"}
# server_side stats whose id holds a client name: why that text states no rule for the stat
NAMED_UNRELATED = {
    "item_destroyed_on_death": "the buff named Death is a Royale zone debuff",
    "map_extra_content_weighting": "the Extra Content popup lists the content kinds and states no weighting",
    "map_ignore_rogue_exile_rarity_bias": "the Rarity and Rogue Exile popups state no spawn rarity bias",
}
DUMMY = "dummy_stat_display_nothing"
# tables that show a placeholder modifier is in use, and the mod type that names no rule
LIVE_TABLES = (("RogueExileModBonuses", "Mod"), ("Incursion2MutatedUniqueModsClient", "Mods"))
UNNAMED_MOD_TYPE = "DummyStatDisplayNothing"

# tables that carry a claim; a reference from any other table is not evidence
VISUAL_TABLES = ("ItemisedVisualEffect", "SkillArtVariations", "DamageWhenHitEffects", "PreloadFromStats",
                 "GameObjectTasksFromStats", "GroundEffectTypes", "GenericSkillIndicator", "HudVisualsFromStat",
                 "ItemVisualsReplacedWithStat", "MeleeTrailsAdditive")
PANEL_TABLES = ("CharacterPanelStats",)
PANEL = ("quality_hide_display_character_panel", "display_statset_hide_usage_stats",
         "display_skill_poisons_without_hit")  # stats the panel table uses to show or hide a row
# the reader functions that were read for each stat that rests on the executable; other loads of the index are not evidence
READERS = {
    "base_skill_show_average_damage_instead_of_dps": ("0x2770c10",), "base_deal_no_damage": ("0x2718090",),
    "charge_elder_art_variation": ("0x2841fd0", "0x28422d0", "0x2842730"),
    "frenzy_charge_blood_coated_art_variation": ("0x28422d0",), "frenzy_charge_blood_dance_art_variation": ("0x28422d0",),
    "power_charge_redflare_conduit_art_variation": ("0x2842730",),
    "unique_kingsguard_endurance_art_variation": ("0x2841fd0",), "unique_oros_sacrifice_frenzy_art_variation": ("0x28422d0",),
    "power_siphon_unique_elemental_art_variation": ("0x2837320",), "unique_arm_of_saresh_zombie_art_variation": ("0x2782780",),
    "parry_skill_art_variation_from_item": ("0x2807ad0",), "werebear_unique_art_variation": ("0x28373d0", "0x283c710"),
    "werewolf_art_variation_from_unique": ("0x283c7b0", "0x283c850", "0x283d420"),
    "use_thunderfist_art_variation": ("0x2807890", "0x2807950"), "broken_armour_consume_art_variation": ("0x27f2ca0",),
    "impale_art_variation": ("0x27f2f70",), "impale_visuals_are_ice": ("0x27f2f70",),
    "support_pin_spell_pinned_art_variation": ("0x27f1c20",), "support_scouring_flame_ignite_art_variation": ("0x27f1da0",),
    "has_gloomform_visuals": ("0x2836fd0",),
    "visual_hit_effect_physical_is_blood": ("0x2326490",), "visual_hit_effect_physical_is_wind": ("0x2326490",),
    "play_debeons_dirge_sounds": ("0x195210",), "play_tempestuous_steel_sounds": ("0x195210",),
    "sound_on_kill_wolf_call": ("0x195210",), "sound_on_rare_kill_ice_whisper": ("0x195210",),
    "play_jack_the_axe_sounds": ("0x193b40",), "use_goddess_player_audio": ("0x193b40",),
    "dps_display_statset_index": ("0xbffba0",),
    "titan_expanded_main_inventory": ("0xa499e0", "0xa58600", "0xa588e0", "0x199f8f0", "0x22e49c0"),
    "item_generation_can_have_multiple_crafted_mods": ("0x2138d60", "0x2301450"),
    "local_can_have_additional_crafted_mods": ("0x2138d60", "0x2301450"), "local_item_can_be_instilled": ("0x2b76430",),
    "local_item_can_have_x_additional_enchantments": ("0x55ca40",),
    "cannon_ball_footsteps": ("0x18d2cf0",), "footstep_effect_variation": ("0x232f650",),
    "bluetongue_sword_glows_blue": ("0x18d2cf0",), "redbeak_sword_glows_red": ("0x18d2cf0",),
    "muzzle_flash_animation_index": ("0x1d11060",), "local_off_hand_visual_identity_override_hash": ("0x2b9e330",),
}
EXE = Path("C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2/PathOfExileSteam.exe")
INDEX = Path(os.environ.get("LOCALAPPDATA", ".")) / "pob2-exe-analysis" / BUILD / "index" / "stat_index.sqlite"

# (reason, evidence kinds that must hold, what the readers do, stats)
GROUPS = [
    ("loot: rarity, quantity, gold, drops and fishing change what drops, not the character. Converters of rarity or quantity "
     "into damage or life are separate stats and stay missing", ("description",), "",
     ["killed_monster_dropped_item_quantity_+%_when_frozen", "killed_monster_dropped_item_rarity_+%_on_crit",
      "killed_monster_dropped_item_rarity_+%_when_frozen", "killed_monster_dropped_item_rarity_+%_when_shocked",
      "magic_monster_dropped_item_rarity_+%", "normal_monster_dropped_item_quantity_+%",
      "quantity_of_items_dropped_by_maimed_enemies_+%", "rarity_of_items_dropped_by_maimed_enemies_+%",
      "local_display_aura_allies_have_increased_item_rarity_+%", "gold_+%_from_enemies",
      "additional_scroll_of_wisdom_drop_chance_%", "magic_items_drop_identified", "item_drops_on_death",
      "chance_for_double_items_from_heist_chests_%", "fish_quantity_+%", "fish_rarity_+%", "fishing_hook_type",
      "fishing_line_strength_+%", "fishing_lure_type", "fishing_pool_consumption_+%", "fishing_range_+%"]),
    ("inventory size: its text adds inventory slots through a carried chest; the readers are inventory code", ("description", "executable"),
     "readers of the inventory window and of item placement in it", ["titan_expanded_main_inventory"]),
    ("item crafting: which modifiers an item may take, or a craft that rewrites it; the item's own modifiers carry any effect",
     ("description",), "",
     ["display_item_can_also_roll_ring_mods", "dummy_display_stat_rune_chaos_convert",
      "dummy_display_stat_rune_cold_convert", "dummy_display_stat_rune_create_jewel_socket",
      "dummy_display_stat_rune_fire_convert", "dummy_display_stat_rune_lightning_convert",
      "dummy_display_stat_rune_olroths_legacy", "dummy_display_stat_rune_upgrade", "essence_abyss_guaranteed_pick",
      "warping_rune_add_item_tag_1", "warping_rune_add_item_tag_2", "warping_rune_add_item_tag_3",
      "warping_rune_add_item_tag_4", "warping_rune_add_item_tag_5", "warping_rune_add_item_tag_6"]),
    ("item crafting: the reader limits how many modifiers, instils or enchantments the item may take",
     ("description", "executable"), "readers of the crafting eligibility and affix limits",
     ["item_generation_can_have_multiple_crafted_mods", "local_can_have_additional_crafted_mods", "local_item_can_be_instilled",
      "local_item_can_have_x_additional_enchantments"]),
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
      "quality_display_supercharged_slam_is_gem", "quality_display_tornado_shot_is_gem",
      "quality_display_active_skill_required_number_of_combo_stacks_is_gem", "quality_display_arsonist_is_gem",
      "quality_display_base_number_of_crossbow_bolts_is_gem", "quality_display_contagion_is_gem", "quality_display_earthquake_is_gem",
      "quality_display_freezing_mark_is_gem", "quality_display_herald_of_blood_is_gem", "quality_display_mana_tempest_is_gem",
      "quality_display_trinity_is_gem", "quality_display_warding_steel_is_gem",
      "quality_stat_elemental_power_elemental_damage_+%_final_per_power_charge_is_gem"]),
    ("skill panel flag: a description lists it beside the stat that carries the number", ("description",), "",
     ["frozen_locus_crystal_display_stat", "shield_wall_segment_display_stat"]),
    ("skill panel flag: the readers are the skill panel's damage lines, which use it to pick the statset shown",
     ("description", "executable"), "0xbffba0 picks the statset; its callers build the panel's damage lines",
     ["dps_display_statset_index"]),
    ("skill panel flag: its only reader turns it into the choice between the damage of a use and damage per second, and only the skill "
     "panel's damage lines read that choice", ("executable",), "the calculation of the choice; the walk lists what reads it",
     ["base_skill_show_average_damage_instead_of_dps"]),
    ("no-damage flag: a yes or no without a number. It says that the stat set deals no damage, which the engine honours by giving no hit "
     "(catalog/no_damage.py)", ("executable",), "the calculation of deal_no_damage, which returns 1 for it", ["base_deal_no_damage"]),
    ("skill panel flag: the character panel table lists it to pick the rows shown", ("table",), "",
     ["quality_hide_display_character_panel"]),
    ("cosmetic line: the text names a look or a glow and nothing else", ("description",), "",
     ["unique_loris_lantern_golden_light", "celestial_footprints_from_item", "silver_footprints_from_item",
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
    ("skill panel flag: the character panel table lists it only as a condition that hides rows (use time, cooldown, reload). The stats behind "
     "the rows are units of their own", ("table",), "", ["display_statset_hide_usage_stats"]),
    ("enemy marker: the dump table of skill indicators maps the stat to a marker model over enemies that meet a condition; the condition's own "
     "rule is not on this stat", ("table",), "",
     ["active_skill_show_crush_range", "active_skill_show_freeze_range", "active_skill_show_overload_range",
      "active_skill_show_assassins_mark_freeze_range", "active_skill_show_assassins_mark_overload_range",
      "active_skill_show_assassins_mark_pin_range", "active_skill_show_primed_for_vipers_bite", "active_skill_show_stars_aligned"]),
    ("enemy marker", ("executable",), "the calculation of a flag that the dump table of skill indicators (GenericSkillIndicator) maps to a marker "
     "model; nothing else reads the flag than the fill of that marker",
     ["active_skill_show_cull_range", "skill_show_decay_indicator_when_enemies_have_X_decay"]),
    ("interface", ("executable",), "the readers draw the minion frames, the skill indicators, the command marker, the enemy life bar or its "
     "category label",
     ["hide_minion_frame", "disable_all_skill_indicators", "command_skill_no_command_marker", "can_see_monster_categories",
      "unique_reveal_weakness_art_variation"]),
    ("interface: it shows the categories of monsters, information without a number; it grants can_see_monster_categories, which only the "
     "enemy life bar and label read", ("description",), "", ["skill_can_see_monster_categories"]),
    ("wording: the line totals a value that the twelve connected nodes carry as base_physical_damage_reduction_rating_no_display (check_totals)",
     ("description",), "", ["connected_notables_grant_armour_display"]),
    ("wording: a heading above the node's other stats, or a note on a blank node that another choice comes first", ("description",), "",
     ["dummy_description_black_venom_impales", "dummy_display_cadigans_forge", "dummy_master_at_arms_warband_required"]),
    ("experience: it changes how fast a level is reached, not a number at a level", ("description", "executable"),
     "the calculation of virtual_experience_gain_+%, which no other function reads", ["experience_gain_+%", "experience_gain_+%_per_5_levels"]),
    ("experience of gems: it changes how fast a gem level is reached, not a number at a level", ("description",), "",
     ["corrupted_gem_experience_gain_+%", "local_socketed_gems_in_blue_sockets_experience_gained_+%"]),
    ("item crafting: which modifiers or corruption outcomes an item may take; the modifiers it then has carry any effect", ("description",), "",
     ["item_generation_cannot_roll_attack_affixes", "item_generation_cannot_roll_caster_affixes",
      "soul_core_cannot_roll_no_outcome_with_corruption", "local_force_corruption_outcome_two_enchants"]),
    ("item crafting: which changes an item accepts; the modifiers it then has carry any effect", ("description", "executable"),
     "the readers refuse a crafting action with an error code, or show the refusal in the item popup",
     ["item_generation_cannot_change_prefixes", "item_generation_cannot_change_suffixes", "local_item_allow_modification_while_corrupted"]),
    ("size in town: it changes the character's model size only in a town, hideout or heist hub, where no combat happens", ("executable",),
     "the calculation of actor_scale_+%, which adds it only when the area is a town, hideout or heist hub",
     ["demigods_virtue", "demigods_duty", "demigods_loyalty", "demigods_valor", "demigods_fortitude", "demigods_judgement",
      "actor_scale_+%_in_town_hideout"]),
    ("cosmetic line: the text names footprints and nothing else", ("description", "executable"), "the reader picks the footprint effect",
     ["blood_footprints_from_item"]),
    ("art choice: a dump table maps the stat to the look of the mana globe, an item model or a weapon trail", ("table",), "",
     ["mana_globe_is_lava", "play_makoto_chaos_slash_effects_on_strikes"]),
    ("art choice", ("executable",), "the readers pick an art variation or a cosmetic override of a skill, ailment, ground effect or minion",
     ["electrocute_art_variation", "shock_art_variation", "use_unique_purple_shock_effect", "use_unique_blackflame_ignite_effect",
      "ground_caustic_art_variation", "skill_stealth_art_variation", "base_skill_shade_duplicant_art_variation", "mace_fire_skills_are_blue",
      "enable_grand_design_clip_handling"]),
    ("hit effect look", ("executable",), "the readers pick or preload the effect shown on a hit (ItemisedVisualEffect, material colour)",
     ["damage_hit_effect_index", "lightning_coil_replace_damage_hit_effect_index", "visual_hit_effect_physical_is_green"]),
    ("visual effect", ("executable",), "the readers preload or attach an effect, a model or an animation name",
     ["firewall_attached_projectile_effect_mtx", "enable_lioneyes_glow_task", "ignore_muzzle_flash_animation_name_override",
      "visual_flaming_arrows", "local_sheath_displays_as_if_one_handed", "terrain_arrow_attachment_chance_reduction_+%"]),
    ("sound or camera", ("executable",), "where the reader tests it, it only plays or skips a sound or a screen shake",
     ["unique_rat_cage_chance_to_squeak_when_hit_by_fire_damage", "active_skill_disable_impact_audio",
      "damage_does_not_screenshake_on_crit", "skill_does_not_play_block_sound"]),
    ("targeting: where a projectile starts and which way it points. A score takes the targets a projectile meets and the distance to them as "
     "declared inputs, and no count, hit, chance or time comes from the start point", ("executable",),
     "the readers compute the start position and the direction of a projectile, and move the start back to a target that stands between it and "
     "the character",
     ["projectile_uses_contact_position", "projectile_uses_contact_direction", "maintain_projectile_direction_when_using_contact_position",
      "check_for_targets_between_initiator_and_projectile_source", "projectiles_not_offset"]),
    ("controls: how long a pressed key waits for its turn, whether the action may start in the aiming stance, and which weapon set an "
     "action takes. None is a number of the action itself", ("executable",),
     "the readers keep or drop a queued action, answer yes or no for the stance, or pick the weapon set",
     ["action_allowed_queue_time_override_ms", "action_can_be_used_in_aiming_stance", "action_can_be_used_in_upward_aiming_stance",
      "can_be_used_instantly_in_any_set"]),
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


def index_readers(stat):
    """The functions the stat index lists for a stat that is not in READERS. Each needs a verdict in stat_status_walk.py, from
    reading it, and the walk fails on one without: the repository holds no new list of ids with addresses."""
    db = sqlite3.connect(f"file:{INDEX.as_posix()}?mode=ro", uri=True)
    return [hex(f) for f, in db.execute("select distinct r.func from refs r join stats s on s.idx = r.stat where s.id = ? "
                                        "and r.role != 'write' order by r.func", (stat,))]


def counted(readers):
    return f"{len(readers)} function{'s' * (len(readers) != 1)} of the stat index, verdicts in scripts/stat_status_walk.py"


def build(scan, desc):
    out, bad = {}, []
    for reason, kinds, readers, stats in GROUPS:
        for stat in stats:
            found = scan[stat]
            getters = sorted({u["function"] for u in found["exe"] if u["getter"]})
            names = PANEL_TABLES if stat in PANEL else VISUAL_TABLES if "table" in kinds else ()
            tables = sorted(t for t in found["tables"] if t.split(".")[0] in names)
            evidence = []
            if stat in desc:
                evidence.append({"kind": "description", "ref": desc[stat][:3], "entries": len(desc[stat])})
            if tables:
                evidence.append({"kind": "table", "ref": tables})
            used = list(READERS.get(stat) or (index_readers(stat) if "executable" in kinds else ()))
            # the scan names the unwind chunk, the index the function: with the index present it decides
            # (for a stat outside READERS the walk's verdict on each function is the check)
            absent = confirmed(stat, used) if INDEX.is_file() else [r for r in used if r not in getters]
            if absent:
                bad.append(f"{stat}: readers {absent} do not load it")
            if used:
                ev = {"kind": "executable", "ref": used if stat in READERS else [counted(used)]}
                if readers:
                    ev["note"] = readers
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


def kept_open(scan, desc, classified):
    """{stat: {reason, evidence, search}} of the stats that were looked at and stay open."""
    out = {}
    for reason, converter, kind, refs, stats in KEPT_OPEN:
        for stat in stats:
            if stat in classified or stat in out:
                raise ValueError(f"{stat}: listed twice")
            ref = list(refs or (desc[stat][:3] if kind == "description" else [f for f, _ in CONVERTERS[converter]]))
            out[stat] = {"reason": reason, "evidence": [{"kind": kind, "ref": ref}], "search": {"index": scan[stat]["index"]}}
    return out


def table(dump, name):
    with open(dump / "tables" / f"{name}.jsonl", encoding="utf-8") as f:
        cols = [c["name"] for c in json.loads(f.readline())["columns"]]
        return [dict(zip(cols, json.loads(line))) for line in f]


def texts(dump, stat):
    """(description entries that list the stat, their English text)."""
    n, text = 0, []
    with open(dump / "descriptions.jsonl", encoding="utf-8") as f:
        for line in f:
            e = json.loads(line)
            if stat in e.get("stats", []):
                n += 1
                text += [v.get("text", "") for v in e.get("variants", []) if v.get("lang") == "English"]
    return n, "".join(text).strip()


def index_search(stat):
    db = sqlite3.connect(f"file:{INDEX.as_posix()}?mode=ro", uri=True)
    idx, status = db.execute("select idx, status from stats where id = ?", (stat,)).fetchone()
    return idx, status, db.execute("select count(*) from unresolved").fetchone()[0]


def searches(dump, stat, terms, found):
    """The server_side record of a stat nothing reads."""
    n, text = texts(dump, stat)
    idx, status, unresolved = index_search(stat)
    if text or status not in ("no reference found", "input only"):
        raise ValueError(f"{stat}: not a no-reader stat (status {status}, text {bool(text)})")
    return idx, {
        "dump": {"terms": terms, "result": found},
        "executable": {"result": f"stat index: {status}; {unresolved} run-time getter calls take an index no load names, "
                                 "which this search cannot tie to any stat", "functions": []},
        "no_reader": {"index_status": status, "unresolved_sites": unresolved, "description_entries": n, "description_text": ""}}


def words_of(text):
    text = re.sub(r"\[(?:[^\]|]*\|)?([^\]]*)\]", r"\1", text).lower().replace("'", "").replace("\u2019", "")
    return [w[:-1] if len(w) > 3 and w.endswith("s") else w for w in re.findall(r"[a-z0-9]+", text)]


def named_in(dump, stat):
    """"Table: name" of each popup, buff or skill whose name the stat id holds as consecutive words."""
    words, out = words_of(stat.replace("_", " ")), set()
    for name, column in NAME_TABLES:
        for r in table(dump, name):
            n = words_of(r[column] or "")
            if n and not (len(n) == 1 and (len(n[0]) < 4 or n[0] in NOT_A_NAME)) and any(
                    words[i:i + len(n)] == n for i in range(len(words) - len(n) + 1)):
                out.add(f"{name}: {r[column]}")
    return sorted(out)


def server_side(dump, desc):
    import client_dump
    out = {}
    for stat in SERVER_SIDE:
        words = stat.replace("_", " ").replace("+%", "").replace("+", "").strip()
        hits = [client_dump.search(dump, t) for t in (stat, words)]
        refs = sorted({f"{h['table']}.{h['column']}" for h in hits[0]["tables"] if h["table"] != "Stats"})
        found = (f"id: {hits[0]['counts']['table_hits']} table cells ({', '.join(refs) or 'only the Stats row'}), "
                 f"{hits[0]['counts']['file_hits']} text lines; key words: {hits[1]['counts']['table_hits']} table cells, "
                 f"{hits[1]['counts']['file_hits']} text lines")
        named = named_in(dump, stat)
        if bool(named) != (stat in NAMED_UNRELATED):
            raise ValueError(f"{stat}: client names in the id {named}; read their text, then list the stat in NAMED_UNRELATED or "
                             "leave it missing")
        if named:
            found += f"; named {', '.join(named)}: {NAMED_UNRELATED[stat]}"
        idx, rec = searches(dump, stat, [stat, words, *(n.split(": ", 1)[1] for n in named)], found)
        n = rec["no_reader"]["description_entries"]
        evidence = [{"kind": "description", "ref": desc[stat][:3], "entries": n}] if n else []
        evidence.append({"kind": "table", "ref": refs or ["Stats.Id"]})
        out[stat] = {"status": "server_side", "reason": "a value the client's data carries and no client code or text gives a "
                     "rule for", "evidence": evidence, "searches": rec, "search": {"index": idx}}
    return out


def mod_rules(dump):
    """Per-unit rules of the placeholder stat: it says "display nothing", so each modifier that carries only it is decided by
    that modifier's own table rows. A modifier no table shows in use, or whose mod type names a rule, stays missing."""
    mods, types = table(dump, "Mods"), table(dump, "ModType")
    granted = {r["Mod"]["id"] for r in table(dump, "ModGrantedSkills")}
    used = {m["id"] for name, col in LIVE_TABLES for r in table(dump, name)
            for m in (r[col] if isinstance(r[col], list) else [r[col]])}
    # UniqueSoulEntrapment points at Mods by row number (an untyped column): every row it holds is one of the Domhan modifiers
    held = {mods[x["r"]]["Id"] for r in table(dump, "UniqueSoulEntrapment") for x in r["_col5"]}
    if not held or not all(m.startswith("UniqueDomhan") for m in held):
        raise ValueError("UniqueSoulEntrapment._col5 no longer reads as rows of Mods")
    used |= held
    stats = [r["Id"] for r in table(dump, "Stats")]
    stated = {r["Mod"]["id"] for r in table(dump, "RogueExileModBonuses")  # it says what the modifier does
              if any(stats[s["r"]] != DUMMY for s in r["Stats"])}
    only = [m for m in mods if m["Stat1"] and m["Stat1"]["id"] == DUMMY and not any(m[f"Stat{n}"] for n in range(2, 9))]
    grant = sorted(m["Id"] for m in only if m["Id"] in granted)
    rest = sorted(m["Id"] for m in only if m["Id"] not in granted and m["Id"] in used and m["Id"] not in stated and m["ModType"]
                  and types[m["ModType"]["r"]]["Name"] == UNNAMED_MOD_TYPE)
    exe = EXE.read_bytes()
    named = [m for m in rest if m.encode() in exe or m.encode("utf-16le") in exe]
    db = sqlite3.connect(f"file:{(dump / 'index.sqlite').as_posix()}?mode=ro", uri=True)
    lines = [m for m in rest if db.execute("select 1 from linefts where linefts match ? limit 1", (f'"{m}"',)).fetchone()]
    if named or lines:
        raise ValueError(f"mods named in the executable or a text file, read them: {named[:5]} {lines[:5]}")
    idx, rec = searches(dump, DUMMY, [DUMMY, "each modifier id"],
                        f"{len(rest)} modifier ids: none is in a text file or a string of the executable; the placeholder's "
                        "description has no text; their mod type is the placeholder's own name")
    index = {"search": {"index": idx}}
    return [
        {"stat": DUMMY, "status": "non_scoring", "entities": grant, "needs_unit": "<grants a skill>", **index,
         "reason": "the placeholder of a modifier that grants a skill: the grant is its own unit",
         "evidence": [{"kind": "table", "ref": ["ModGrantedSkills.Mod"]}]},
        {"stat": DUMMY, "status": "server_side", "entities": rest, **index, "searches": rec,
         "reason": "a table shows the modifier in use, its only stat is the placeholder and nothing names a rule for it",
         "evidence": [{"kind": "table", "ref": [*(f"{name}.{col}" for name, col in LIVE_TABLES), "UniqueSoulEntrapment._col5"]}]},
    ]


def skill_grant_rules(dump, desc):
    """Per-unit rules of the lines "Grants Skill: ..." on modifiers that carry nothing else and grant a skill."""
    mods, granted = table(dump, "Mods"), {r["Mod"]["id"] for r in table(dump, "ModGrantedSkills")}
    held = {}
    for m in mods:
        s = m["Stat1"] and m["Stat1"]["id"]
        if s and s.startswith("dummy_display_conquerors_") and m["Id"] in granted and not any(m[f"Stat{n}"] for n in range(2, 9)):
            held.setdefault(s, []).append(m["Id"])
    return [{"stat": s, "status": "non_scoring", "entities": sorted(ids), "needs_unit": "<grants a skill>", "search": {"index": index_search(s)[0]},
             "reason": "a line that names the skill the modifier grants, without a number: the grant is its own unit",
             "evidence": [{"kind": "description", "ref": desc[s][:3], "entries": len(desc[s])},
                          {"kind": "table", "ref": ["ModGrantedSkills.Mod"]}]} for s, ids in sorted(held.items())]


# Stats that are a panel row or a wording of a rule another stat of the same entity states: {stat: (reason, {carrier: entities})}
WITHOUT_HIT = "display_skill_poisons_without_hit"
CARRIED = {
    WITHOUT_HIT: ("skill panel flag: it shows the poison rows of a skill without a hit", {
        "display_fake_attack_hit_gas_poison": ["AcidicConcoctionPlayer", "GasArrowPlayer", "PestilentVolleyPlayer", "ReleaseToxinsPlayer",
                                               "ToxicGrenadePlayer"],
        "display_fake_attack_hit_poison": ["PoisonBurstArrowPlayer"]}),
    "local_jewel_display_radius_change": ("wording: the line says to which size the jewel's radius goes", {
        "local_jewel_effect_base_radius": ["CraftedJewelRadiusExtraLargeSize", "JewelRadiusLargeSize", "JewelRadiusMediumSize"]}),
    "display_additional_socketable_mods_for_idols": ("interface: only the function that writes an item's property lines reads it", {
        "local_non_fox_idols_gain_additional_socketable_mods": ["soulcore:235:socketed"]}),
}


def carried_rules(scan, desc):
    import stat_status_walk
    known, out = stat_status_walk.verdicts(), []
    for stat, (reason, carriers) in CARRIED.items():
        tables = sorted(t for t in scan[stat]["tables"] if stat in PANEL and t.split(".")[0] in PANEL_TABLES)
        readers = index_readers(stat)
        if any(known.get(r) != "display" for r in readers) or not (tables or readers):
            raise ValueError(f"{stat}: no panel row and no reader, or a reader that is not display: {readers}")
        evidence = [{"kind": "description", "ref": desc[stat][:3], "entries": len(desc[stat])}] if stat in desc else []
        evidence += [{"kind": "table", "ref": tables}] if tables else []
        evidence += [{"kind": "executable", "ref": [counted(readers)]}] if readers else []
        out += [{"stat": stat, "status": "non_scoring", "entities": ids, "needs_unit": carrier, "search": {"index": scan[stat]["index"]},
                 "reason": f"{reason}; {carrier} on the same entity states the rule", "evidence": evidence}
                for carrier, ids in carriers.items()]
    return out


# A line that totals what other nodes give: {node: (its stat, the stat of the other nodes, their id prefix and number)}
TOTALS = {"AscendancyWarrior3Notable6_0": ("connected_notables_grant_armour_display", "base_physical_damage_reduction_rating_no_display",
                                           "AscendancyWarrior3Notable6_", 12)}


def check_totals(dump):
    """The value a totalling line states for each connected node is the value each of those nodes carries."""
    nodes = {r["Id"]: {s["id"]: r[f"Stat{n}Value"] for n, s in enumerate(r["Stats"][:5], 1)} for r in table(dump, "PassiveSkills")
             if r["Id"].startswith(tuple(t[2] for t in TOTALS.values()))}
    for node, (stat, part, prefix, count) in TOTALS.items():
        given = [v.get(part) for x, v in nodes.items() if x != node and x.startswith(prefix)]
        if given != [nodes[node][stat]] * count:
            raise ValueError(f"{node}: {stat} {nodes[node][stat]} is not what its {count} nodes carry: {given}")


def open_stats(collection, classified, desc, scan, kept):
    """{family: {bucket: [stat]}} of the unclassified, unmodeled stats of the four families. `combat` is to be assigned."""
    import coverage_map as cm
    units = cm.analyse(json.loads(collection.read_text(encoding="utf-8")))["units"]
    out = {f: {"combat": set(), "undecided": set()} for f in FAMILIES}
    feeders = {s for _, converter, _, _, stats in KEPT_OPEN if converter for s in stats}
    for u in units:
        s = u["stat"]
        if u["family"] not in out or s in classified or u["status"] not in ("missing", "neutral", "ignored", "gate"):
            continue
        read = any(x["getter"] for x in scan.get(s, {}).get("exe", ()))
        combat = not UNDECIDED.search(s) and (s in desc or (read and QUANTITY.search(s)))
        if s in kept:  # decided by hand above: a converter feeds a combat number, the others are not settled
            combat = s in feeders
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
        print("\n".join(sorted([s for g in GROUPS for s in g[3]] + [s for g in KEPT_OPEN for s in g[4]] + SERVER_SIDE + list(CARRIED))))
        return
    scan = json.loads(args.scan.read_text(encoding="utf-8"))["stats"]
    desc = descriptions(args.dump)
    stats = {**build(scan, desc), **server_side(args.dump, desc)}
    kept = kept_open(scan, desc, stats)
    check_totals(args.dump)
    rules = mod_rules(args.dump) + skill_grant_rules(args.dump, desc) + carried_rules(scan, desc)
    OUT.write_text(json.dumps({"build": BUILD, "stats": stats, "open": kept, "units": rules}, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(len(stats), "stats classified")
    import stat_status_walk  # the guard reads the downstream walk, so it is rewritten with the data
    stat_status_walk.main([])
    if args.collection:
        OPEN.parent.mkdir(parents=True, exist_ok=True)
        OPEN.write_text(json.dumps(open_stats(args.collection, stats, desc, scan, kept), indent=1, sort_keys=True) + "\n",
                        encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
