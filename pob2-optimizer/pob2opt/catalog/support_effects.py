"""Support gem stats that the hit support catalog (`catalog.hit_supports`, v4) does not apply, read for the opt-in support score (#379).

`catalog.support_effects/1` holds, for every support effect of the client: its type expressions, its stats per level (constants, flags
and level values), the cost multiplier and the cooldown it gives (GrantedEffectsPerLevel), and the rows the v4 grammar reads. The
vocabulary (VOCAB) gives the stats this module adds a channel: a hit row, a skill level, the cooldown, or a stat of the ailment,
elemental ailment, stun, leech, delivery or persistent models. A stat's channel comes from the client's gem wording: `capture` checks that
the wording still holds the phrase the channel was read from, so a reworded stat stops the capture. See docs/specs/support-effects.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files, read_tables
from ..domain.identity import content_hash
from . import client_stats, hit_supports as hs

SCHEMA = "catalog.support_effects/1"
LEVEL_COLUMNS = ("GrantedEffect", "Level", "Cooldown", "StoredUses")
POPUPS = ("Exposure", "ArcaneSurge", "VampiricBoost", "Mysticism", "Echo", "Aftershock", "Repeat",
          "Seal", "Recently", "AncestralBoost")
WEAPON_TABLES = (("WieldableClasses", ("ItemClass",)), ("ItemClasses", ("Id",)))  # a support's weapon restriction names rows of the first

# ---------------------------------------------------------------------------------------------------------------------
# The vocabulary: stat id -> (channel, arguments, phrase). phrase: a regex the client's wording of the stat must match (None: the
# client gives the stat no wording; it is read by its id). Channels:
#   row      (name, kind, types, requires, tags): a hit row with the stat's value
#   fixed    (name, kind, types, requires, tags, value): a flag that gives a hit row of a fixed value
#   level    (skill type or None, number of other supports or None): gem levels of the supported skill
#   no       (damage types): the skill deals none of them
#   max_more (damage type): more maximum damage of the type
#   distance ("far" or "near", limits in tenths of a metre, name, kind, types, tags): a value that depends on the declared distance
#   seconds  (scenario name, cap stat or number, name, kind, tags): a value per second of a declared time, up to the cap
#   cooldown ("inc" | "more")
#   hits     (rule): more hits of one use on the same target (`combat.support_effects.hit_count`)
#   model    (model names): the stat goes to the model under its own id
#   side     ("stun", role, target): a stat only supports carry, read by the stun score: role "control" by `combat.crowd_control`, the others through `combat.support_stats`
#   global   (stat id, skill id prefix or None): while the supported persistent skill is active, the character has the stat
#   buff     (event, effect, duration stat): a buff the event gives; its share of time weights the effect
#   seals    (most seals, seal interval, repeat damage): repeats of a sealed skill for each seal a use breaks
#   states   (rule, other stats): a value that changes from use to use (`evaluation.support_score._states`)
#   spectral (damage, damage of the skill's own projectile, duration, delay, most): Spectral Projectiles (`combat.support_pace.spectral`).
#            The two damage stats are not in the vocabulary: the hit rows read them, by the projectile they name
#   usage    ("stationary" | "move"): the skill can be used only after standing still, or moving, for the stat's number
#   with     (stat id): a number the named stat's channel uses
# ---------------------------------------------------------------------------------------------------------------------
_E = ("fire", "cold", "lightning")


# more damage of a spectral projectile, and of the skill's own
SPECTRAL_DAMAGE = ("support_spectral_arrows_damage_+%_final_with_spectral_projectiles", "support_spectral_arrows_damage_+%_final_with_non_spectral_projectiles")


def _row(name, kind, phrase, types=None, requires=(), tags=()):
    return ("row", (name, kind, types, tuple(requires), tuple(tags)), phrase)


def _gain(to, phrase, source=""):
    return _row(f"{source}DamageGainAs{to}", "EXTRA", phrase)


VOCAB = {
    # damage gained as extra damage, penetration, critical hits, speed
    "non_skill_base_all_damage_%_to_gain_as_fire": _gain("Fire", r"gain .* damage as extra fire"),
    "non_skill_base_all_damage_%_to_gain_as_cold": _gain("Cold", r"gain .* damage as extra cold"),
    "non_skill_base_all_damage_%_to_gain_as_lightning": _gain("Lightning", r"as extra lightning"),
    "non_skill_base_all_damage_%_to_gain_as_chaos": _gain("Chaos", r"as extra chaos"),
    "non_skill_base_all_damage_%_to_gain_as_physical": _gain("Physical", r"as extra physical"),
    "non_skill_base_fire_damage_%_to_gain_as_chaos": _gain("Chaos", r"fire damage as extra chaos", "Fire"),
    "non_skill_base_cold_damage_%_to_gain_as_chaos": _gain("Chaos", r"cold damage as extra chaos", "Cold"),
    "non_skill_base_lightning_damage_%_to_gain_as_chaos": _gain("Chaos", r"lightning damage as extra chaos", "Lightning"),
    "non_skill_base_physical_damage_%_to_gain_as_chaos": _gain("Chaos", r"physical damage as extra chaos", "Physical"),
    "non_skill_base_all_damage_%_to_gain_as_fire_with_attacks_vs_burning_enemies":
        _row("DamageGainAsFire", "EXTRA", r"extra fire .* against ignited", None, ("against Ignited Enemies",), ("Attack",)),
    "base_reduce_enemy_fire_resistance_%": _row("FirePenetration", "PENETRATE", r"penetrate .* fire resistance"),
    "base_reduce_enemy_cold_resistance_%": _row("ColdPenetration", "PENETRATE", r"penetrate .* cold resistance"),
    "base_reduce_enemy_lightning_resistance_%": _row("LightningPenetration", "PENETRATE", r"penetrate .* lightning"),
    # penetration stops at zero resistance, so penetrating the most resistance there is (100) leaves none
    "hits_ignore_enemy_fire_resistance": ("fixed", ("FirePenetration", "PENETRATE", None, (), (), 100), r"ignore enemy fire resistance"),
    "base_critical_strike_multiplier_+": _row("CritMultiplier", "INC", r"critical damage bonus"),
    "support_overextend_critical_strike_multiplier_+%_final": _row("CritMultiplier", "MORE", r"more critical damage bonus"),
    "support_crit_cooldown_crit_chance_+%_final": _row("CritChance", "MORE", r"more chance to critically hit"),
    "support_unseen_critical_strike_chance_+%_final_vs_blinded_enemies":
        _row("CritChance", "MORE", r"critically hit blinded", None, ("against Blinded Enemies",)),
    "support_unseen_critical_damage_multiplier_+%_final_vs_blinded_enemies":
        _row("CritMultiplier", "MORE", r"damage bonus .* blinded", None, ("against Blinded Enemies",)),
    "support_surprise_attack_ambushing_critical_strike_chance_+%_final":
        _row("CritChance", "MORE", r"hit chance when ambush", None, ("with Ambushing Skills",)),
    "support_surprise_attack_ambushing_critical_strike_multiplier_+%_final":
        _row("CritMultiplier", "MORE", r"damage bonus when ambush", None, ("with Ambushing Skills",)),
    "support_slow_cast_cast_speed_+%_final": _row("Speed", "MORE", r"more cast speed", None, (), ("Spell",)),
    # damage multipliers the v4 grammar refuses
    "support_faster_attacks_damage_+%_final": _row("Damage", "MORE", r"deal .* more damage"),
    "support_deceleration_projectile_damage_+%_final": _row("Damage", "MORE", r"projectiles .* more damage", None, (), ("Projectile",)),
    "support_long_fuse_detonation_damage_+%_final": _row("Damage", "MORE", r"detonations .* more damage"),
    "support_executioner_damage_vs_enemies_on_low_life_+%_final":
        _row("Damage", "MORE", r"enemies that are on low life", None, ("against Enemies that are on Low Life",)),
    "support_executioner_damage_+%_final_while_on_low_life":
        _row("Damage", "MORE", r"hits while you are on low life", None, ("while on Low Life",)),
    "support_max_attack_damage_+%_final_if_current_poise_is_nonzero":
        _row("Damage", "MORE", r"while you have stun buildup", None, ("while you have Stun Buildup",), ("Attack",)),
    "support_window_of_opportunity_perfect_timing_damage_+%_final":
        _row("Damage", "MORE", r"released with perfect", None, ("when released with Perfect Timing",)),
    "support_lightning_inhibitor_fire_and_cold_damage_+%_final_if_you_have_a_lightning_infusion":
        _row("Damage", "MORE", r"fire and cold damage if", ("fire", "cold"), ("if you have a Lightning Infusion",)),
    "support_heft_maximum_physical_damage_+%_final": ("max_more", ("physical",), r"maximum physical hit"),
    "deal_no_elemental_damage": ("no", _E, r"deal no elemental damage"),
    "base_deal_no_chaos_damage": ("no", ("chaos",), r"deal no chaos damage"),
    "support_far_combat_attack_damage_+%_final_from_distance":
        ("distance", ("far", 35, 70, "Damage", "MORE", None, ("Attack",)), r"7 metres.* 3\.5 metres"),
    "support_reach_accuracy_within_2m_+%_final":
        ("distance", ("near", 20, 20, "Accuracy", "MORE", None, ("Attack",)), r"accuracy .* within two"),
    "support_chanelling_damage_+%_final_per_second_channelling":
        ("seconds", ("channelling", "support_channelling_damage_cap", 1, "Damage", "MORE", ()), r"second spent channel"),
    "support_channelling_damage_cap": ("with", ("support_chanelling_damage_+%_final_per_second_channelling",), r"up to"),
    "support_unmoving_damage_+%_final_per_250_ms_stationary":
        ("seconds", ("stationary", "support_unmoving_damage_multiplier_cap", 4, "Damage", "MORE", ()), r"been stationary"),
    "support_unmoving_damage_multiplier_cap": ("with", ("support_unmoving_damage_+%_final_per_250_ms_stationary",), r"up to|stationary"),
    # gem levels
    "supported_active_skill_gem_level_+": ("level", (None, None), r"level of supported"),
    "supported_active_skill_gem_level_+_if_no_other_supports": ("level", (None, 0), r"if no other supports"),
    "supported_active_skill_gem_level_+_if_one_other_support": ("level", (None, 1), r"if exactly one other support"),
    "supported_active_skill_gem_level_+_if_two_other_supports": ("level", (None, 2), r"exactly two other"),
    "supported_physical_skill_gem_level_+": ("level", ("Physical", None), r"level of supported physical"),
    "supported_fire_skill_gem_level_+": ("level", ("Fire", None), r"level of supported fire"),
    "supported_cold_skill_gem_level_+": ("level", ("Cold", None), r"level of supported cold"),
    "supported_lightning_skill_gem_level_+": ("level", ("Lightning", None), r"level of supported lightning"),
    "supported_chaos_skill_gem_level_+": ("level", ("Chaos", None), r"level of supported chaos"),
    # cooldown
    "base_cooldown_speed_+%": ("cooldown", ("inc",), r"increased cooldown recovery"),
    "support_cooldown_reduction_cooldown_recovery_+%": ("cooldown", ("inc",), r"increased cooldown recovery"),
    "base_cooldown_speed_+%_final": ("cooldown", ("more",), r"more cooldown recovery"),
    "support_hourglass_display_cooldown_time_ms": ("cooldown", ("added",), r"have a cooldown of"),
    # hits of one use
    "slam_aftershock_chance_%": ("hits", ("aftershock",), r"to cause an aftershock"),
    "chance_to_aftershock_+%_per_250_ms_attack_time": ("hits", ("aftershock_time",), r"aftershocks for every quarter"),
    "support_slam_chance_for_one_additional_aftershock_%": ("hits", ("aftershock_1",), r"an additional aftershock"),
    "support_slam_chance_for_two_additional_aftershocks_%": ("hits", ("aftershock_2",), r"two additional after"),
    "support_slam_chance_for_three_additional_aftershocks_%": ("hits", ("aftershock_3",), r"three additional after"),
    "support_spell_echo_number_of_echo_cascades": ("hits", ("echo",), r"supported spells echo"),
    # stats the ailment, elemental ailment, leech and delivery models read under the same id
    "base_chance_to_poison_on_hit_%": ("model", ("ailments",), r"chance to poison"),
    "base_chance_to_inflict_bleeding_%": ("model", ("ailments",), r"chance to inflict bleeding"),
    "number_of_additional_poison_stacks": ("model", ("ailments",), r"at the same time"),
    "base_bleed_duration_+%": ("model", ("ailments",), r"increased bleeding duration"),
    "ignite_duration_+%": ("model", ("ailments",), r"increased ignite duration"),
    "base_chaos_damage_can_ignite": ("model", ("ailments",), r"chaos .* flammability"),
    "support_decay_decay_inflicted_+%_final": ("model", ("ailments",), r"more decay"),
    "shock_effect_+%": ("model", ("elemental",), r"increased magnitude of shock"),
    "shock_duration_+%": ("model", ("elemental",), r"increased shock duration"),
    "freeze_duration_+%": ("model", ("elemental",), r"increased freeze duration"),
    "base_lightning_damage_can_electrocute": ("model", ("elemental",), None),
    "chaos_damage_can_freeze": ("model", ("elemental",), r"chaos .* to freeze"),
    "chaos_damage_can_shock": ("model", ("elemental",), r"chaos .* to shock"),
    "physical_damage_can_freeze": ("model", ("elemental",), r"physical .* to freeze"),
    "base_life_leech_from_physical_attack_damage_permyriad": ("model", ("leech",), r"damage .* as life"),
    "base_mana_leech_from_physical_attack_damage_permyriad": ("model", ("leech",), r"damage .* as mana"),
    "always_pierce": ("model", ("delivery",), r"pierce all targets"),
    "base_chance_to_pierce_%": ("model", ("delivery",), r"surpassing chance to pierce"),
    "base_skill_area_of_effect_+%": ("model", ("delivery",), r"increased area of effect"),
    # damaging ailments: `catalog.dot_rules` holds what each stat does, and is the only reader (`combat.dot_rules`)
    "faster_burn_%": ("model", ("ailments",), r"ignites .* faster"),
    "support_ignition_chance_to_ignite_+%_final": ("model", ("ailments",), r"more flammability magnitude"),
    "support_stronger_ignites_ignite_effect_+%_final": ("model", ("ailments",), r"more magnitude of ignite"),
    "support_scouring_flame_ignite_effect_+%_final": ("model", ("ailments",), r"more magnitude of ignite"),
    "support_deadly_poison_poison_effect_+%_final": ("model", ("ailments",), r"more magnitude of poison"),
    "support_deep_cuts_bleeding_effect_+%_final": ("model", ("ailments",), r"more magnitude of bleeding"),
    "support_swift_affliction_damaging_ailment_effect_+%_final": ("model", ("ailments",), r"magnitude of damaging"),
    "support_swift_affliction_skill_effect_and_damaging_ailment_duration_+%_final":
        ("model", ("ailments",), r"and damaging ailments"),
    "support_multi_poison_poison_duration_+%_final": ("model", ("ailments",), r"more poison duration"),
    "ignite_effect_+%_final_against_frozen_enemies": ("model", ("ailments",), r"ignite inflicted on frozen"),
    "mixed_maladies_bleed_effect_+%_final_vs_poisoned": ("model", ("ailments",), r"bleeding .* against poisoned"),
    "mixed_maladies_poison_effect_+%_final_vs_bleeding": ("model", ("ailments",), r"poison .* against bleeding"),
    "base_bleed_chance_is_poison_chance_instead": ("model", ("ailments",), r"from their base chance to poison"),
    "base_poison_chance_is_bleed_chance_instead": ("model", ("ailments",), r"from their base chance to inflict bleeding"),
    "cannot_cause_bleeding": ("model", ("ailments",), r"cannot inflict bleeding"),
    "never_ignite": ("model", ("ailments",), r"cannot ignite"),
    "support_rapid_decay_damage_over_time_+%_final": ("model", ("ailments",), r"non-ailment damage over"),
    "support_acrimony_damage_over_time_+%_final": ("model", ("ailments",), r"non-ailment damage over"),
    "support_derange_damage_over_time_+%_final": ("model", ("ailments",), r"non-ailment damage over"),
    # both groups of ailments
    "support_ailment_cooldown_ailment_chance_+%_final": ("model", ("ailments", "elemental"),
                                                         r"more chance to inflict ailments"),
    "cannot_inflict_elemental_ailments": ("model", ("ailments", "elemental"), r"inflict elemental ailm"),
    "active_skill_never_freeze_shock_ignite": ("model", ("ailments", "elemental"), r"freeze, shock or ignite"),
    # shock, chill, freeze, electrocute: `catalog.elemental_ailments` holds what each stat does
    "support_conduction_chance_to_shock_+%_final": ("model", ("elemental",), r"more chance to shock"),
    "support_innervate_chance_to_shock_+%_final": ("model", ("elemental",), r"more chance to shock"),
    "support_lasting_shock_chance_to_shock_+%_final": ("model", ("elemental",), r"more chance to shock"),
    "support_hypothermia_hit_damage_freeze_multiplier_+%_final": ("model", ("elemental",), r"more freeze buildup"),
    "support_winterblast_chill_effect_+%_final": ("model", ("elemental",), r"more effect of chill"),
    "active_skill_electrocute_duration_+%_final": ("model", ("elemental",), r"more electrocution duration"),
    "never_freeze": ("model", ("elemental",), r"cannot cause freeze buildup"),
    "never_shock": ("model", ("elemental",), r"cannot inflict shock"),
    # stun
    "support_overpower_hit_damage_stun_multiplier_+%_final": ("side", ("stun", "control", ()), r"more stun buildup"),
    "support_brink_hit_damage_stun_multiplier_+%_final": ("side", ("stun", "control", ()), r"more stun buildup"),
    "support_fury_hit_damage_stun_multiplier_+%_final": ("side", ("stun", "control", ()), r"stun buildup"),
    "support_ruthless_big_hit_stun_damage_+%_final": ("side", ("stun", "buildup_every", "support_ruthless_big_hit_max_count"), r"more stun buildup"),
    "support_ruthless_big_hit_max_count": ("with", ("support_ruthless_big_hit_stun_damage_+%_final",), r"use of supported attacks"),
    "cannot_cause_stun_but_allow_stun_buildup": ("side", ("stun", "cannot_heavy", ()), r"cannot reach 100%"),
    "support_pin_buildup_pin_instead_of_stun": ("side", ("stun", "control", ()), r"cannot cause stun buildup"),
    "support_pin_physical_damage_can_pin": ("side", ("stun", "control", ()), r"physical damage .* pinning"),
    "support_pin_pin_buildup_+%_final": ("side", ("stun", "control", ()), r"more pin buildup"),
    "support_pin_pin_duration_+%_final": ("side", ("stun", "control", ()), r"pin .* more duration"),
    "support_pinned_pin_duration_+%_final": ("side", ("stun", "control", ()), r"pin .* more duration"),
    "cannot_pin": ("side", ("stun", "control", ()), r"cannot cause pin"),
    "cannot_daze": ("side", ("stun", "control", ()), r"cannot inflict daze"),
    "spell_daze_on_critical_hit_dealing_physical_damage": ("side", ("stun", "daze_on_crit", ()), r"daze on critically hitting"),
    "support_steadfast_stun_threshold_+%_final_while_channelling": ("side", ("stun", "threshold_more", ()), r"threshold while channel"),
    "support_unbreakable_light_stun_threshold_+%_final_while_performing_action":
        ("side", ("stun", "threshold_more", ()), r"threshold for light stuns"),
    # persistent skills: what the character has while the supported skill is active
    "support_precision_accuracy_rating_+%": ("global", ("row", "Accuracy", "INC", (), ("Attack",)), r"accuracy rating while a supp"),
    "support_attack_damage_spirit_cost_attack_damage_+%_on_low_life":
        ("global", ("row", "Damage", "INC", ("while on Low Life",), ("Attack",)), r"attack damage while on low life"),
    "support_clarity_mana_regeneration_rate_+%": ("global", ("stat", "mana_regeneration_rate_+%"), r"mana regeneration rate"),
    "support_vitality_life_regeneration_rate_per_minute_%":
        ("global", ("stat", "life_regeneration_rate_per_minute_%"), r"maximum life per second"),
    "support_cannibalism_recover_%_maximum_life_on_kill": ("global", ("stat", "recover_%_maximum_life_on_kill"), r"life recovered on kill"),
    "support_herbalism_life_recovery_+%_from_life_flasks":
        ("global", ("stat", "flask_life_to_recover_+%"), r"recovery from life flasks"),
    "you_have_mysticism_while_on_full_energy_shield": ("global", ("mysticism",), r"mysticism while"),
    # buffs and debuffs an event of the skill gives
    "support_blazing_crits_gain_%_fire_damage_with_attacks_on_critical_hit":
        ("buff", ("crit", ("DamageGainAsFire", "EXTRA", ("Attack",)), "support_blazing_crits_base_duration_ms"), r"gain .* critically hitting"),
    "support_blazing_crits_base_duration_ms": ("with", ("support_blazing_crits_gain_%_fire_damage_with_attacks_on_critical_hit",), r"for .* second"),
    "support_innervate_buff_grant_%_added_lightning_attack_damage":
        ("buff", ("shock_or_electrocute", ("DamageGainAsLightning", "EXTRA", ()), "support_innervate_buff_base_duration_ms"), r"shocking or electroc"),
    "support_innervate_buff_base_duration_ms": ("with", ("support_innervate_buff_grant_%_added_lightning_attack_damage",), r"for .* seconds"),
    "support_ice_bite_buff_grant_%_added_cold_attack_damage":
        ("buff", ("freeze", ("DamageGainAsCold", "EXTRA", ()), "support_ice_bite_base_buff_duration"), r"ice bite .* extra cold"),
    "support_ice_bite_base_buff_duration": ("with", ("support_ice_bite_buff_grant_%_added_cold_attack_damage",), r"duration is"),
    "support_ice_bite_vs_unique_buff_duration_+%_final": ("with", ("support_ice_bite_buff_grant_%_added_cold_attack_damage",), r"ice bite duration"),
    "support_fury_buff_grant_%_added_physical_damage":
        ("buff", ("heavy_stun", ("DamageGainAsPhysical", "EXTRA", ()), "support_fury_base_buff_duration"), r"gain .* heavy stunning"),
    "support_fury_base_buff_duration": ("with", ("support_fury_buff_grant_%_added_physical_damage",), r"for .* seconds"),
    "support_stunning_magic_grant_spell_damage_+%_final_buff_on_heavy_stunning":
        ("buff", ("heavy_stun", ("Damage", "MORE", ("Spell",)), "support_stunning_magic_buff_duration_ms"), r"spell damage .* heavy stun"),
    "support_stunning_magic_buff_duration_ms": ("with", ("support_stunning_magic_grant_spell_damage_+%_final_buff_on_heavy_stunning",), r"for .* second"),
    "support_physical_damage_taken_while_bleeding_+%": ("buff", ("bleeding", ("PhysicalDamage", "MORE", ()), None), r"while they are bleeding"),
    "pinned_enemies_have_physical_damage_taken_+%": ("buff", ("pinned", ("PhysicalDamage", "MORE", ()), None), r"pinned .* physical damage"),
    "pinned_enemies_have_enemy_critical_strike_chance_+%_against_self":
        ("buff", ("pinned", ("CritChance", "INC", ()), None), r"pinned .* critical hit chance"),
    "support_debilitate_hit_damage_+%_final_per_poison_stack":
        ("buff", ("poison_stacks", ("Damage", "MORE", ()), "support_debilitate_hit_damage_+%_final_max"), r"hits for each poison"),
    "support_debilitate_hit_damage_+%_final_max": ("with", ("support_debilitate_hit_damage_+%_final_per_poison_stack",), r"up to"),
    "support_charged_shots_%_damage_to_gain_as_lightning":
        ("buff", ("every_uses", ("DamageGainAsLightning", "EXTRA", ()), "support_charged_shots_applies_every_X_shots"), r"shots .* extra lightning"),
    "support_charged_shots_applies_every_X_shots": ("with", ("support_charged_shots_%_damage_to_gain_as_lightning",), r"charged shot"),
    "support_vampiric_strikes_empower_after_x_ms": ("buff", ("one_use_each", ("vampiric",), None), r"vampirically boosted"),
    "your_strikes_are_vampirically_boosted": ("buff", ("always", ("vampiric",), None), r"vampirically boosted"),
    # Ancestral Boost: more damage, or Echoes of a Strike (client 0x2825dd0, 0x2825bf0). The last part names the stat that turns the boost on
    "ancestral_slam_interval_duration":
        ("buff", ("one_use_each", ("ancestral", "damage", "support_ancestral_slam_big_hit_max_count"), None), r"ancestrally boosted, no more"),
    "support_ancestral_slam_big_hit_max_count": ("with", ("ancestral_slam_interval_duration",), None),
    "double_ancestral_boost_effect": ("with", ("ancestral_slam_interval_duration",), r"double effect"),
    "ancestral_call_spirit_strike_interval_ms":
        ("buff", ("one_use_each", ("ancestral", "strike", "support_ancestral_call_strike_is_ancestral_boosted"), None), r"ancestrally boosted once"),
    "support_ancestral_call_strike_is_ancestral_boosted": ("with", ("ancestral_call_spirit_strike_interval_ms",), None),
    "support_infernal_ancestors_spells_have_ancestral_boost_when_cast_interval_ms":
        ("buff", ("one_use_each", ("ancestral", "damage", None), None), r"ancestrally boosted, no more"),
    "strikes_are_ancestrally_boosted": ("buff", ("always", ("ancestral", "strike", None), None), r"ancestrally boosted"),
    "skill_has_spectral_arrows": ("spectral", (*SPECTRAL_DAMAGE, "support_spectral_arrows_base_duration_ms",
                                               "support_spectral_arrows_delay_between_projectiles_ms",
                                               "support_spectral_arrows_maximum_spectral_arrows"), r"create a spectral projectile"),
    "support_spectral_arrows_base_duration_ms": ("with", ("skill_has_spectral_arrows",), r"will fire if no spectral"),
    "support_spectral_arrows_delay_between_projectiles_ms": ("with", ("skill_has_spectral_arrows",), r"spectral projectile fires every"),
    "support_spectral_arrows_maximum_spectral_arrows": ("with", ("skill_has_spectral_arrows",), r"maximum .* spectral"),
    "skill_cannot_be_used_unless_stationary_for_X_ms": ("usage", ("stationary",), r"unless you have been stationary"),
    "skill_unusable_until_moved_X_distance": ("usage", ("move",), r"after you have moved"),
    "support_arcane_surge_gain_buff_on_%_of_maximum_mana_use_threshold":
        ("buff", ("mana_spent", ("arcane_surge",), "support_arcane_surge_base_duration_ms"), r"arcane surge .* spending"),
    "support_arcane_surge_base_duration_ms": ("with", ("support_arcane_surge_gain_buff_on_%_of_maximum_mana_use_threshold",), r"arcane surge for"),
    "inflict_exposure_for_x_ms_on_ignite": ("buff", ("ignite", ("exposure",), "own"), r"exposure .* on igniting"),
    "inflict_exposure_for_x_ms_on_shock": ("buff", ("shock", ("exposure",), "own"), r"exposure .* on shocking"),
    "support_apply_exposure_for_X_ms_on_freeze": ("buff", ("freeze", ("exposure",), "own"), r"exposure .* freeze"),
    "exposure_effect_+%": _row("ExposureEffect", "INC", r"exposure .* increased effect"),
    "withered_on_hit_chance_%_for_every_100%_target_ailment_threshold_dealt_as_chaos_damage":
        ("model", ("ailments",), r"withered on hit for every"),
    "support_withered_base_duration_ms": ("model", ("ailments",), r"withered lasts"),
    "wither_on_hit_chance_rollovercapped": ("model", ("ailments",), r"can surpass"),
    # sealed skills, and values that change from use to use
    "skill_rapid_fire_repeats_per_broken_seal":
        ("seals", ("base_maximum_seals_for_skill", "support_%_of_total_cast_time_as_base_skill_seal_gain_interval",
                   "support_spell_rapid_fire_repeat_use_damage_+%_final"), r"repeat .* per seal broken"),
    "base_maximum_seals_for_skill": ("with", ("skill_rapid_fire_repeats_per_broken_seal",), r"maximum of .* seal"),
    "support_%_of_total_cast_time_as_base_skill_seal_gain_interval":
        ("with", ("skill_rapid_fire_repeats_per_broken_seal",), r"seal every .* cast time"),
    "support_spell_rapid_fire_repeat_use_damage_+%_final": ("with", ("skill_rapid_fire_repeats_per_broken_seal",), r"more damage when repeating"),
    "support_inevitable_criticals_critical_strike_chance_+%_per_second":
        ("states", ("since_crit", "support_inevitable_criticals_critical_strike_chance_+%_cap",
                    "support_inevitable_criticals_critical_strike_multiplier_+%_final_per_second",
                    "support_inevitable_criticals_critical_strike_multiplier_+%_final_cap"), r"hit chance each second.* lost"),
    "support_inevitable_criticals_critical_strike_chance_+%_cap":
        ("with", ("support_inevitable_criticals_critical_strike_chance_+%_per_second",), r"each second, up to"),
    "support_inevitable_criticals_critical_strike_multiplier_+%_final_per_second":
        ("with", ("support_inevitable_criticals_critical_strike_chance_+%_per_second",), r"damage bonus each second.* lost"),
    "support_inevitable_criticals_critical_strike_multiplier_+%_final_cap":
        ("with", ("support_inevitable_criticals_critical_strike_chance_+%_per_second",), r"each second, up to"),
    "support_measured_speed_attack_speed_+%_final_per_stack":
        ("states", ("recent_uses", "support_measured_speed_maximum_stacks", "support_measured_speed_disabled_ms"),
         r"speed for each time .* recently"),
    "support_measured_speed_maximum_stacks": ("with", ("support_measured_speed_attack_speed_+%_final_per_stack",), r"times within four"),
    "support_measured_speed_disabled_ms": ("with", ("support_measured_speed_attack_speed_+%_final_per_stack",), r"unusable for"),
    "culling_strike_vs_rare_or_unique_enemy": ("side", ("stun", "control", ()), r"against rare or unique"),
}

# Added skill types and flags that change how the supported skill is used: the score of the skill used by the player does not hold.
REFUSED_TYPES = ("Triggered", "UsedByProxy", "UsedByTotem", "HasUsageCondition", "Trap", "Mine", "Meta")
USAGE_STATS = tuple(s for s, v in VOCAB.items() if v[0] == "usage")  # the usage conditions the score knows: HasUsageCondition is then no refusal
REFUSED_STATS = ("skill_unusable", "skill_disabled_unless_cloned")

# What a support takes in exchange, where no model of this score counts it: a build with the support is refused.
_LIFE, _WARD, _CONSUMED = "the life it costs", "the Runic Ward or Energy Shield it costs", "what it consumes on the target no longer holds"
DRAWBACKS = {
    "lose_%_of_life_es_and_mana_when_skill_is_used": "the life, Energy Shield and mana each use loses",
    "sacrifice_%_life_on_skill_use": _LIFE, "base_skill_cost_life_instead_of_mana_%": _LIFE, "blood_magic_skill_life_cost_+%_final": _LIFE,
    "gain_corrupted_blood_%_maximum_life_on_hit": "the damage it does to the player",
    "support_medveds_felling_lose_x%_of_life_per_5_rage_on_skill_use": _LIFE,
    "base_skill_gain_es_cost_%_of_mana_cost": _WARD, "base_skill_ward_cost_as_%_of_life_and_mana_cost": _WARD,
    "base_ward_cost_+_%_of_maximum_ward": _WARD, "base_ward_cost_+": _WARD,
    "daze_self_on_critical_hit_for_X_ms": "the Daze it puts on the player", "shocks_reflected_to_self": "the Shock it puts on the player",
    "lose_%_of_maximum_rage_on_dealing_critical_strike": "the Rage critical hits lose",
    "active_skill_requires_X_glory": "the Glory each use needs", "support_dark_torture_darkness_cost": "the Darkness each use needs",
    "support_consume_X_endurance_charges_on_use": "the charge each use needs",
    "consume_%_of_maximum_mana_flask_charges_on_skill_use": "the flask charges each use needs",
    "consume_%_of_maximum_life_flask_charges_on_skill_use": "the flask charges each use needs",
    "skill_consume_up_to_X_corpses_on_use": "the corpse each use needs",
    "bleeding_monsters_attack_speed_+%": "the attack speed it gives bleeding enemies",
    "can_only_damage_low_life_enemies": "the enemies it cannot damage", "skill_can_only_use_bow": "the bow it needs",
    "aftershock_damage_+%_final_from_support_dual_cascade_aftershocks": "the damage Aftershocks lose",
    "support_melee_damage_+%_final_vs_lower_percent_life_target": "the damage it loses against enemies with less life than the player",
    "support_timerot_stacks_gained_per_500_ms": "the armour and evasion it costs",
    "hazards_trigger_at_end_of_duration_instead": "the delay of its hazards",
    "support_echoing_cry_warcry_monster_power_+%_final": "the Monster Power it costs",
    "consume_enemy_freeze_to_trigger_morrigan_ward": _CONSUMED, "consume_freeze_on_hit_to_inflict_corrupted_blood_%_damage_dealt": _CONSUMED,
    "support_active_skill_consume_enemy_freeze_to_gain_damage_+%_final": _CONSUMED,
    "consume_ignite_freeze_shock_on_hit_to_trigger_elemental_discharge": _CONSUMED, "consume_all_freeze_on_ignite": _CONSUMED,
    "pillar_of_flame_consume_ignite_to_create_X_pillars": _CONSUMED,
}
# Drawbacks of reach and time that one target in reach does not show. The score is kept but not ranked, unless the delivery model read them.
SHAPE = ("support_concentrated_effect_skill_area_of_effect_+%_final", "support_area_of_effect_+%_final", "base_skill_area_of_effect_+%",
         "support_upheaval_area_of_effect_+%_final", "support_spell_cascade_area_of_effect_+%_final",
         "support_reduced_duration_skill_effect_duration_+%_final", "support_slower_projectiles_projectile_speed_+%_final",
         "support_titanic_arrows_projectile_speed_+%_final", "support_pierce_projectile_damage_+%_final_if_pierced_enemy",
         "support_fork_forked_projectile_damage_+%_final", "support_chaotic_assassination_skill_effect_duration_+%_final",
         "support_limit_skill_effect_duration_+%_final", "support_multiple_arrows_projectile_speed_+%_final",
         "branching_fissure_damage_+%_final", "branching_fissure_area_of_effect_+%_final", "perfect_timing_window_ms_+%", "chilled_ground_applies_%_freeze_multiplier_taken")  # a drawback when the value is below 0
SHAPE_UP = ("support_deliberation_movement_speed_penalty_+%_final_while_performing_action", "skill_detonation_time_+%",
            "projectiles_nova", "projectiles_spiral", "random_projectile_direction", "enemies_within_x_units_avoid_your_projectiles")  # above 0


def plain(text):
    """The wording with the client's markup, line breaks and case removed."""
    return re.sub(r"\s+", " ", re.sub(r"\[(?:[^\]|]*\|)?([^\]]*)\]", r"\1", text).replace("\\n", " ")).lower()


def wordings(entry):
    """The plain wordings of a stat description (a `stat_text` entry, or None)."""
    if not entry:
        return []
    return [plain(str(line)) for line in _lines(entry)]


def _lines(x):
    if isinstance(x, str):
        return [x]
    if isinstance(x, dict):
        return [s for v in x.values() for s in _lines(v)]
    if isinstance(x, (list, tuple)):
        return [s for v in x for s in _lines(v)]
    return []


def _number(pattern, text, what):
    m = re.search(pattern, text)
    if not m:
        raise ValueError(f"the {what} popup no longer states its rule")
    return int(m.group(1))


def rules_from_text(popups):
    """The numbers the client's keyword popups state for the buffs and debuffs supports give."""
    p = {k: plain(v) for k, v in popups.items()}
    out = {
        "exposure_points": _number(r"resistances by -(\d+)%", p["Exposure"], "Exposure"),
        "exposure_less": {k: _number(rf"(\d+)% less exposure effect on {k}", p["Exposure"], "Exposure") for k in ("magic", "rare", "unique")},
        "arcane_surge_cast_speed": _number(r"(\d+)% increased cast speed", p["ArcaneSurge"], "Arcane Surge"),
        "arcane_surge_mana_regeneration_more": _number(r"(\d+)% more mana regeneration rate", p["ArcaneSurge"], "Arcane Surge"),
        "vampiric_physical_more": _number(r"(\d+)% more physical", p["VampiricBoost"], "Vampiric Boost"),
        "vampiric_life_leech": _number(r"leech (\d+)%", p["VampiricBoost"], "Vampiric Boost"),
        "repeat_time_pct": _number(r"(\d+)% longer", p["Repeat"], "Repeat"),
        "recently_s": _number(r"past (\d+) seconds", p["Recently"], "Recently"),
        "mysticism_spell_damage_more": _number(r"(\d+)% more spell damage", p["Mysticism"], "Mysticism"),
        "ancestral_boost_more": _number(r"(\d+)% more damage", p["AncestralBoost"], "Ancestral Boost"),
        "ancestral_strike_echoes": 2,  # the popup says "two", checked below; the client calculates 2 x the effect (0x2825bf0)
        "clone_echo_less": _number(r"echo deals (\d+)% less", p["Echo"], "Echo"),
    }
    if "two ancestral spirits" not in p["AncestralBoost"]:
        raise ValueError("the Ancestral Boost popup no longer states the spirits of a Strike")
    if "seals are broken" not in p["Seal"]:
        raise ValueError("the Seal popup no longer states when seals are broken")
    if "damage as the initial" not in p["Aftershock"]:
        raise ValueError("the Aftershock popup no longer states its damage")
    return out


def _record(tables, er, cooldowns):
    """One support effect of the snapshot: types, levels and stats."""
    rec = hs._record(tables, er)
    row = tables["GrantedEffects"][er]
    const = [[s, v] for s, v in rec["constants"]] + [[s, 1] for s in rec["implicit"]]
    levels = {}
    for lv in rec["levels"]:
        cd = cooldowns.get((er, lv["level"]))
        levels[str(lv["level"])] = {"stats": const + [[s, v] for s, v in lv["float_stats"] + lv["additional_stats"]], "cost_pct": lv["cost_pct"],
                                    **({"cooldown_ms": cd[0], "stored_uses": cd[1]} if cd else {})}
    return {"allowed": rec["allowed"], "excluded": rec["excluded"], "added": rec["added"], "weapons": list(rec["weapons"]),
            "gems_only": bool(row["SupportsGemsOnly"]) if "SupportsGemsOnly" in row else False, "levels": levels}


def build(tables, cooldowns, client, popups, wieldable=()):
    """The snapshot body. tables: the client tables the support catalog reads; cooldowns: {(effect row, level): (ms, uses)};
    client: `client_stats.load_support` output; popups: {id: definition}; wieldable: the item class id of each WieldableClasses row
    (without them a weapon restriction keeps its row numbers, which no weapon matches)."""
    ids = {s["Id"] for s in tables["Stats"]}
    for stat, (channel, _, phrase) in VOCAB.items():
        if stat not in ids:
            raise ValueError(f"the client has no stat {stat}")
        if phrase is not None and not any(re.search(phrase, w) for w in wordings(client["text"].get(stat))):
            raise ValueError(f"{stat}: the client's wording no longer says {phrase!r} ({channel})")
    supports, rows = {}, {}
    for er, row in enumerate(tables["GrantedEffects"]):
        if row["IsSupport"] is not True:
            continue
        try:
            got = _record(tables, er, cooldowns)
        except ValueError:
            continue  # unreadable levels: not in the snapshot, so a build that carries it is refused
        eid = row["Id"]
        if wieldable:
            got["weapons"] = sorted(wieldable[w] for w in got["weapons"])
        supports[eid] = got
        for stat in {s for lv in got["levels"].values() for s, _ in lv["stats"]}:
            if stat in VOCAB or stat in hs._IMPLICIT_NEUTRAL:
                continue
            c = hs.stat_class(stat, client, eid, "v4")
            if c["status"] == "modeled" and c["kind"] != "PENETRATE":
                rows.setdefault(eid, {})[stat] = {k: (list(v) if isinstance(v, tuple) else v) for k, v in c.items()
                                                  if k in ("name", "kind", "types", "tags", "requires", "part", "ramp")}
    entries = [{"mods": [{**c, "stat": s, "value": 1} for s, c in r.items()]} for r in rows.values()]
    words = hs.game_requires(entries, client)
    for r in rows.values():
        for stat, c in r.items():
            c["requires"] = list(words.get(stat, [w.replace("_", " ") for w in c["requires"]]))
    return {"schema": SCHEMA, "rules": rules_from_text(popups), "stats": sorted(VOCAB), "supports": supports, "rows": rows}


def capture(install, tools):
    build_id, versions, digest, raw = read_tables(install, tools, typed3=True)
    build2, _, _, files = read_files(install, tools, (), (("GrantedEffectsPerLevel", LEVEL_COLUMNS), ("KeywordPopups", ("Id", "Definition")), *WEAPON_TABLES))
    if build2 != build_id:
        raise ValueError("the client changed during capture")
    client = client_stats.load_support(client_stats.capture(install, tools), client_stats.capture_support(install, tools))
    popups = {r["Id"]: r["Definition"] for r in files["tables"]["KeywordPopups"] if r["Id"] in POPUPS}
    if sorted(popups) != sorted(POPUPS):
        raise ValueError("KeywordPopups lacks " + ", ".join(sorted(set(POPUPS) - set(popups))))
    cooldowns = {(r["GrantedEffect"], r["Level"]): (r["Cooldown"], r["StoredUses"]) for r in files["tables"]["GrantedEffectsPerLevel"] if r["Cooldown"]}
    classes = files["tables"]["ItemClasses"]
    body = build(raw["tables"], cooldowns, client, popups, [classes[r["ItemClass"]]["Id"] for r in files["tables"]["WieldableClasses"]])
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest}}


def load(snapshot, digest):
    """The snapshot, checked against the pinned hash."""
    if not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA:
        raise ValueError(f"expected a {SCHEMA} snapshot")
    if content_hash(snapshot) != digest:
        raise ValueError("stale support effects snapshot: " + content_hash(snapshot))
    if snapshot["stats"] != sorted(VOCAB):
        raise ValueError("the support effects snapshot was captured with another vocabulary")
    return snapshot


def main():
    import argparse
    import json
    from pathlib import Path
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--install", type=Path, required=True)
    ap.add_argument("--tools", type=Path, required=True)
    ap.add_argument("--out", type=Path, required=True)
    args = ap.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    args.out.write_text(json.dumps(snap), encoding="utf-8")
    print(content_hash(snap), len(snap["supports"]), "supports")


if __name__ == "__main__":
    main()
