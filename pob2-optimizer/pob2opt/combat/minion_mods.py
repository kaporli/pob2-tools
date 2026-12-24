"""The parent's minion, companion, ally and shade modifiers for `evaluation.minion_score` (#330, opt-in).

`combat.minions.collect` sums the stats of its own table; this module reads the rest: every stat of `READS`, with the attribute, life,
count or state it depends on, the player's own stats that depend on minions (`PLAYER`), and the stats of the minion skill (`SKILL`) and of
its supports. The combination rules (which contributors add up, which product is rounded, what "per N" rounds to) are those of the client
executable's registered formulas (docs/specs/minion-score.md, `scripts/exe_minion_formulas.py`).

A stat is `modeled` when the build alone decides its value (its attributes and pools included) and `modeled_declared` when a state or a
count in the scenario does. A stat without its declared input is skipped with the reason, never guessed.
"""
from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction

from . import minion_own, minions, support_families
from .modifiers import rnd

READER = "evaluation/minion_score.py (opt-in minion score, ClientScorer.score_minions)"
TYPES = ("physical", "fire", "cold", "lightning", "chaos")
ELEMENTS = ("fire", "cold", "lightning")
BUILD_FACTS = frozenset({"max_life", "strength", "dexterity", "evasion"})  # from the build; every other fact is declared (`counts`)

# States (`Scenario.conditions`).
PRESENCE, SKILL_USED, HIT, KILLED = "in your presence", "used a minion skill recently", "hit recently", "minions killed recently"
REVIVED, HERALD, NOT_FULL_MANA, OFFERINGS = "revived recently", "affected by a herald", "missing mana", "two different offerings"
COMPANIONS_ONLY, FULL_WARD, SHIFTED, NOT_LOW_MANA = "only companions active", "on low ward", "shapeshifted", "not on low mana"
IMMOBILISED, COMMANDED, COMPANION_NEAR, DIED = "enemy immobilised", "command used recently", "companion in presence", "minion died recently"
AILING = "enemy shocked, frozen or ignited"  # what a Hydra attacks
CONDITIONS = frozenset({PRESENCE, SKILL_USED, HIT, KILLED, REVIVED, HERALD, NOT_FULL_MANA, OFFERINGS, COMPANIONS_ONLY, FULL_WARD, SHIFTED,
                        NOT_LOW_MANA, IMMOBILISED, COMMANDED, COMPANION_NEAR, DIED, AILING})
# Counts (`Scenario.counts`).
COUNTS = frozenset({"tribute", "devotion", "rage", "recent_attack_crits", "maximum_power_charges", "active_spectres", "active_skeletons",
                    "rampage_stacks", "command_skills_used", "idols", "unique_jewels", "dead_companion_types",
                    "undead_reviving_types", "puppet_master", "companion_types_in_presence", "active_minions", "souls",
                    "parent_melee_attacks", "ravens", "corpses_per_minute", "power_killed_per_minute", "effect_uses_per_minute"})


@dataclass(frozen=True)
class Read:
    """field: the sum the value adds to. scope: "map" (the client's MinionStats row, with its minion types), "companion", "zombie", "spectre", "offering", "any"
    (the client text names every minion), "shade". per: (fact, divisor): the value counts once for every whole `divisor` of the fact.
    need: the declared state it asks for."""

    field: str
    scope: str = "map"
    per: tuple | None = None
    need: str | None = None

    @property
    def declared(self):
        """Whether the value waits for something the scenario declares: a state, a count, a command or shades."""
        return (self.need is not None or self.scope == "shade" or self.field == "command_cdr"
                or (self.per is not None and self.per[0] not in BUILD_FACTS))


def _r(*a, **k):
    return Read(*a, **k)


READS = {
    # increased damage: one additive pool (virtual_minion_damage_+%, RVA 0x2782470)
    "base_spectre_maximum_life_+%": _r("life_inc", "spectre"),  # added to spectre_maximum_life_+% (0x2715d40)
    "minion_damage_+%_if_enemy_hit_recently": _r("damage_inc", "any", need=HIT),
    "minion_damage_+%_while_affected_by_a_herald": _r("damage_inc", "any", need=HERALD),
    "minion_damage_+%_if_have_used_a_minion_skill_recently": _r("damage_inc", "any", need=SKILL_USED),
    "minion_damage_+%_while_missing_mana": _r("damage_inc", "any", need=NOT_FULL_MANA),
    "support_minion_damage_spirit_cost_minion_damage_+%_while_missing_mana": _r("damage_inc", "any", need=NOT_FULL_MANA),
    "minion_damage_+%_while_you_have_at_least_two_different_active_offerings": _r("damage_inc", need=OFFERINGS),
    "minion_damage_+%_per_100_max_life": _r("damage_inc", "any", ("max_life", 100)),
    "minion_damage_+%_per_5_dex": _r("damage_inc", "any", ("dexterity", 5)),
    "minion_damage_+%_per_10_tribute": _r("damage_inc", "any", ("tribute", 10)),
    "minion_damage_+%_per_rage": _r("damage_inc", "any", ("rage", 1)),
    "minion_damage_+%_per_10_rampage_stacks": _r("damage_inc", "any", ("rampage_stacks", 10)),
    "minion_damage_+%_per_active_spectre": _r("damage_inc", "any", ("active_spectres", 1)),
    "minion_damage_+%_per_different_command_skills_used_in_last_15_seconds": _r("damage_inc", "any", ("command_skills_used", 1)),
    "companion_damage_+%": _r("damage_inc", "companion"),
    "companion_damage_+%_per_socketed_idol": _r("damage_inc", "companion", ("idols", 1)),
    "companion_damage_+%_vs_immobilised_enemies": _r("damage_inc", "companion", need=IMMOBILISED),
    "allies_in_presence_damage_+%": _r("damage_inc", "any", need=PRESENCE),
    # attack speed (0x27963d0) and critical hits (0x27d8a20, 0x27d8cf0)
    "minion_attack_speed_+%_per_50_dex": _r("attack_speed_inc", "any", ("dexterity", 50)),
    "minion_attack_speed_+%_per_50_tribute": _r("attack_speed_inc", "any", ("tribute", 50)),
    "minion_attack_speed_+%_per_five_rage": _r("attack_speed_inc", "any", ("rage", 5)),
    "minion_attack_speed_+%_per_rage": _r("attack_speed_inc", "any", ("rage", 1)),
    "minion_attack_and_cast_speed_+%_per_10_devotion": _r("attack_speed_inc", "any", ("devotion", 10)),
    "minion_attack_and_cast_speed_+%_per_active_skeleton": _r("attack_speed_inc", "any", ("active_skeletons", 1)),
    "minion_attack_and_cast_speed_+%_while_affected_by_a_herald": _r("attack_speed_inc", "any", need=HERALD),
    "allies_in_presence_attack_speed_+%": _r("attack_speed_inc", "any", need=PRESENCE),
    "minion_cast_speed_+%": _r("cast_speed_inc"),
    "skeleton_cast_speed_+%": _r("cast_speed_inc"),
    "allies_in_presence_cast_speed_+%": _r("cast_speed_inc", "any", need=PRESENCE),
    "you_and_allies_in_presence_cast_speed_+%": _r("cast_speed_inc", "any", need=PRESENCE),
    "minion_critical_strike_chance_+%_per_100_max_life": _r("crit_chance_inc", "any", ("max_life", 100)),
    "minion_critical_strike_chance_+%_per_maximum_power_charge": _r("crit_chance_inc", "any", ("maximum_power_charges", 1)),
    "minion_critical_strike_multiplier_+_per_stackable_unique_jewel": _r("crit_bonus_inc", "any", ("unique_jewels", 1)),
    "allies_in_presence_critical_strike_chance_+%": _r("crit_chance_inc", "any", need=PRESENCE),
    "allies_in_presence_critical_strike_multiplier_+": _r("crit_bonus_inc", "any", need=PRESENCE),
    # damage gained as another type and flat damage
    "companion_%_damage_as_chaos": _r("DamageGainAsChaos", "companion"),
    "companion_%_damage_as_cold": _r("DamageGainAsCold", "companion"),
    "allies_in_presence_non_skill_base_all_damage_%_to_gain_as_chaos": _r("DamageGainAsChaos", "any", need=PRESENCE),
    "allies_in_presence_damage_%_to_gain_as_fire": _r("DamageGainAsFire", "any", need=PRESENCE),
    "minion_non_skill_base_elemental_damage_%_to_gain_as_chaos": _r("elemental_gain_chaos"),
    "minion_attack_minimum_added_physical_damage": _r("added_min_physical"),
    "minion_attack_maximum_added_physical_damage": _r("added_max_physical"),
    "minion_attack_added_cold_damage_as_%_parent_maximum_life": _r("added_cold_life_pct", "any"),
    **{f"allies_in_presence_attack_{a}_added_{t}_damage": _r(f"added_{b}_{t}", "any", need=PRESENCE)
       for a, b in (("minimum", "min"), ("maximum", "max")) for t in TYPES},
    # finals
    "zombie_physical_damage_+%_final": _r("physical_final"),
    "companion_damage_+%_final_from_idol_per_different_dead_companion": _r("damage_final", "companion", ("dead_companion_types", 1)),
    # life, energy shield and defences
    "minion_maximum_life_%_to_gain_as_maximum_energy_shield": _r("es_from_life"),
    "minion_evasion_rating_+%": _r("evasion_inc"),
    "minion_additional_physical_damage_reduction_%": _r("reduction"),
    "minion_physical_hit_and_dot_damage_%_taken_as_lightning": _r("taken_as_lightning"),
    "minion_base_maximum_fire_damage_resistance_%": _r("max_resist_fire"),
    "minion_base_maximum_cold_damage_resistance_%": _r("max_resist_cold"),
    "minion_base_maximum_lightning_damage_resistance_%": _r("max_resist_lightning"),
    # the spike of an offering (`combat.offerings`): its life and duration, and the effect of its buff
    "offering_life_+%": _r("life_inc", "offering"),
    "offering_duration_+%": _r("duration_inc", "offering"),
    "offering_spells_effect_+%": _r("offering_effect", "offering"),
    "offerings_cannot_be_damaged_if_created_recently": _r("offering_safe", "offering"),
    "zombie_chaos_elemental_damage_resistance_%": _r("resist_all"),
    "allies_in_presence_resist_all_elements_%": _r("resist_elemental", "any", need=PRESENCE),
    "you_and_allies_in_presence_attack_speed_+%": _r("attack_speed_inc", "any", need=PRESENCE),
    "you_and_allies_in_presence_cooldown_speed_+%": _r("cooldown", "any", need=PRESENCE),
    "you_and_allies_in_presence_chaos_damage_resistance_%": _r("resist_chaos", "any", need=PRESENCE),
    "companions_in_presence_base_resist_all_elements_%": _r("resist_elemental", "companion_text", need=PRESENCE),
    "companions_in_presence_base_chaos_damage_resistance_%": _r("resist_chaos", "companion_text", need=PRESENCE),
    "minion_resistances_equal_yours": _r("resist_yours"),
    # recovery (per minute values are a minute's amount)
    "minion_life_regeneration_rate_per_minute_%": _r("regen_pct_minute"),
    "minion_life_recovery_rate_+%": _r("recovery_inc"),
    "minion_damage_taken_%_recouped_as_their_life": _r("recoup"),
    "allies_in_presence_life_regeneration_rate_per_minute": _r("regen_minute", "any", need=PRESENCE),
    "allies_in_presence_life_regeneration_rate_per_minute_equal_to_your_maximum_life_%": _r("regen_yours_minute", "any", need=PRESENCE),
    "allies_in_presence_life_regeneration_rate_per_minute_equal_to_their_maximum_life_%": _r("regen_pct_minute", "any", need=PRESENCE),
    "allies_in_your_presence_gain_x_life_regen_per_second_equal_to_%_of_your_maximum_life": _r("regen_yours_second", "any", need=PRESENCE),
    # reviving, limits, durations, command skills
    "minion_resummon_speed_+%": _r("revive_speed", "any"),
    "minion_resummon_speed_+%_if_all_active_minions_are_companions": _r("revive_speed", "any", need=COMPANIONS_ONLY),
    "temporary_minion_limit_+": _r("temporary_limit", "any"),
    "number_of_zombies_allowed_+%": _r("limit_inc", "zombie"),
    "minion_command_skill_cooldown_speed_+%": _r("command_cdr"),
    "minion_cooldown_recovery_+%": _r("cooldown"),
    # buffs with client numbers
    "minions_have_unholy_might": _r("unholy_might", "any"),
    "allies_in_presence_have_unholy_might_while_you_not_on_low_mana": _r("unholy_might", "any", need=(PRESENCE, NOT_LOW_MANA)),
    "grant_unholy_might_to_minions_for_X_ms_when_they_revive": _r("unholy_might", "any", need=REVIVED),
    "minions_are_gigantic": _r("gigantic"),
    "minions_are_gigantic_if_have_revived_recently": _r("gigantic", need=REVIVED),
    "minions_in_presence_have_onslaught_while_you_are_on_low_ward": _r("onslaught", "any", need=(PRESENCE, FULL_WARD)),
    "companions_in_presence_have_onslaught_while_you_are_shapeshifted": _r("onslaught", "companion_text", need=(PRESENCE, SHIFTED)),
    "undead_minions_cannot_die": _r("cannot_die", "undead"),
    "puppet_master_effect_+%": _r("puppet_effect", "any", ("puppet_master", 1)),
    "max_puppet_master_stacks_+": _r("puppet_max", "any", ("puppet_master", 1)),
    # damage of a hit on you that a companion takes, and shades
    "companion_takes_%_damage_before_you": _r("damage_share", "companion_text"),
    "shade_maximum_life_+%": _r("shade_life_inc", "shade"),
    "shade_duration_+%": _r("shade_duration_inc", "shade"),
    "base_number_of_shades_limit_+": _r("shade_limit", "shade"),
    "shades_do_not_expire": _r("shade_no_expiry", "shade"),
}
# Ailment, stun and elemental stats: the client map names the stat the minion gets, and the models of the player's hit read it.
PASSED = ("minion_base_damaging_ailment_effect_+%", "minions_chance_to_poison_on_hit_%", "companion_chance_to_poison_on_hit_%",
          "minion_hit_damage_stun_multiplier_+%", "minion_hit_damage_immobilisation_multiplier_+%")
LEVEL_BOUND = ("minion_base_damaging_ailment_effect_+%", "minion_hit_damage_stun_multiplier_+%", "minion_hit_damage_immobilisation_multiplier_+%")
# Immobilised (client popup): frozen, pinned, heavy stunned or electrocuted, so the buildup of each is increased.
IMMOBILISATION = ("hit_damage_stun_multiplier_+%", "hit_damage_freeze_multiplier_+%", "hit_damage_electrocute_multiplier_+%")
# Limit stats the client adds `temporary_minion_limit_+` to (every limit formula of the executable that loads it).
TEMPORARY_LIMITS = frozenset({
    "maximum_phantasmal_eye_allowed", "number_of_dominated_spectres_allowed", "number_of_husks_allowed", "number_of_living_lightning_allowed",
    "number_of_raging_spirits_allowed", "number_of_skeletal_constructs_allowed", "number_of_spirits_of_solerai_allowed",
    "number_of_verisium_octopus_allowed", "number_of_verisium_runes_allowed", "number_of_wardbound_minions_allowed",
    "number_of_zombies_allowed", "virtual_max_azmerian_swarms", "virtual_maximum_hatching_elementals_allowed",
    "virtual_number_of_wolves_allowed", "virtual_ravenous_swarm_maximum_swarm_count"})
# The player's own stats that depend on minions: stat -> (field, need, per)
PLAYER = {
    "damage_+%_while_in_presence_of_companion": ("damage", COMPANION_NEAR, None),
    "attack_damage_+%_while_ally_in_presence": ("attack_damage", PRESENCE, None),
    "spell_damage_+%_while_companion_in_presence": ("spell_damage", COMPANION_NEAR, None),
    "spell_damage_+%_if_minion_died_recently": ("spell_damage", DIED, None),
    "damage_+%_per_active_minion": ("damage", None, "active_minions"),
    "damage_+%_per_different_companion_in_presence": ("damage", None, "companion_types_in_presence"),
    "minion_damage_increases_and_reductions_also_affects_you": ("minion_damage", None, None),
    "companion_damage_increases_and_reductions_also_affects_you": ("companion_damage", None, None),
}
# The client's words for the state a player stat above waits for. The ordinary score applies the stat when `Build.conditions` (or
# `Build.counts`) holds them, so this module then leaves it out.
PLAYER_WORDS = {
    "damage_+%_while_in_presence_of_companion": "while your Companion is in your Presence",
    "attack_damage_+%_while_ally_in_presence": "while you have an Ally in your Presence",
    "spell_damage_+%_while_companion_in_presence": "while your Companion is in your Presence",
    "spell_damage_+%_if_minion_died_recently": "if a Minion has been killed Recently",
    "damage_+%_per_different_companion_in_presence": "per each different Companion in your Presence",
}
# Supports of the minion skill (values from the minion model snapshot): stat -> (field, scope). "group": the finals the client multiplies
# and rounds to a whole percent together (0x27c5690).
SUPPORT = {
    "support_meat_shield_minion_damage_+%_final": ("group", "any"),
    "feeding_frenzy_minion_damage_+%_final": ("group", "any"),
    "feeding_frenzy_minion_damage_taken_+%_final": ("taken_final", "any"),
    "support_minion_defensive_stance_minion_damage_taken_+%_final": ("taken_final", "any"),
    "support_trusty_companion_minion_life_+%_final": ("life_final", "any"),
    "support_minion_damage_with_non_command_skills_+%_final": ("basic_final", "any"),
    "support_command_skill_damage_+%_final": ("command_final", "any"),
    "support_minions_ignite_for_%_max_life": ("ignite_life_pct", "any"),
    "minion_fire_damage_%_of_maximum_life_taken_per_minute": ("burn_pct_minute", "any"),
    "support_last_gasp_duration_ms": ("last_gasp_ms", "any"),
    "support_loyalty_parent_damage_takes_%_from_companion_life": ("damage_share", "companion_text"),
    "supported_minion_skill_gem_level_+": ("gem_levels", "any"),
    "minions_cannot_be_damaged": ("cannot_be_damaged", "any"),
    "minions_deal_no_damage": ("no_damage", "any"),
    "companions_are_gigantic": ("gigantic", "companion_text"),
    "support_shade_maximum_life_+%_final": ("shade_life_final", "shade"),
    "support_shade_all_elemental_resistance_%": ("shade_resist", "shade"),
    "companion_evasion_rating_+_per_10_summoner_evasion_rating": ("evasion_flat", "companion_text"),
}
SUPPORT_DECLARED = {
    "support_undead_minion_damage_+%_final_per_different_persistent_undead_minion": ("damage_final", "undead", ("undead_reviving_types", 1), None),
    "minion_gain_unholy_might_for_X_ms_on_command": ("unholy_might", "any", None, COMMANDED),
    "support_crazed_minions_non_skill_base_all_damage_%_to_gain_as_cold_if_revived_recently": ("DamageGainAsCold", "any", None, REVIVED),
    "support_crazed_minions_minion_non_skill_base_physical_damage_%_to_convert_to_cold_if_revived_recently":
        ("convert_physical_cold", "any", None, REVIVED),
}
# Supports that carry a stat of the mods' tables.
SUPPORT_SHARED = ("minion_command_skill_cooldown_speed_+%", "minions_are_gigantic", "minion_elemental_resistance_%",
                  "minion_fire_damage_resistance_%", "support_minion_damage_spirit_cost_minion_damage_+%_while_missing_mana")
# Critical bonuses that grow with the player's recent attack critical hits up to a cap (0x27d8a20, 0x27d8cf0): (per, cap, field).
CAPPED = (("minion_critical_strike_chance_+%_per_recent_attack_crit_up_to_cap", "minion_critical_strike_chance_+%_per_recent_attack_crit_cap",
           "crit_chance_inc"),
          ("minion_critical_strike_multiplier_+_per_recent_attack_crit_up_to_cap",
           "minion_critical_strike_multiplier_+_per_recent_attack_crit_cap", "crit_bonus_inc"))
# Minion skill stats: stat -> (field, kind). "per": 1 percent per X of the attribute (rounded down).
SKILL = {
    "minion_1%_damage_+%_per_X_player_strength": ("damage_inc", "strength"),
    "active_skill_minion_1%_attack_speed_+%_per_X_player_dexterity": ("attack_speed_inc", "dexterity"),
    "active_skill_minion_damage_taken_+%_final": ("taken_final", None),
    "minion_elemental_resistance_30%": ("resist_elemental", 30),
    "skill_shade_base_maximum_life": ("shade_base_life", None),
    # what the skill says of its minion's life and level, read by `evaluation.minion_score` through `minion_own`
    **{k: (field, minion_own.SKILL_STATS) for k, field in minion_own.SKILL_STATS.items()},
}
# Stats of single summon skills that `combat.minion_kinds` and `evaluation.minion_gem_score` read: the repeat interval of the beetles, the raven flock, the casts of a
# warded minion and the minions that use the player's gems.
KIND_STATS = ("base_cooldown_modifiable_repeat_interval_ms", "tangmazu_raven_added_to_your_flock_every_x_msec_a_rare_or_unique_enemy_is_in_your_presence",
              "wardbound_minion_maximum_number_of_casts",
              "damage_+%_final_per_skill_socketed_into_minion_gem", "dynamic_minion_skills_used_in_8_seconds_damage_+%_final",
              "meta_demon_caster_supported_skills_damage_+%_final", "meta_demon_cast_speed_multiplier_+%")
ALWAYS_HIT = "not read: the client's intrinsic minion stats say minions always hit, so accuracy changes no result"
AREA = "not read: the minion score has one target, so the area of a minion's hit changes no result"
MOVEMENT = "not read: the minions are always in range in the minion score, so their movement changes no result"
YOU_TOO = "read for the minions in your presence (declared); the same bonus on you is not applied"
FLAG = "a flag the minion score recognises the skill by; it holds no number"
DISPLAY = "a display or animation stat; no score reads it"
COMMAND_FLAG = "a rule of how the command is carried out (targeting, interruption); the command's damage and cooldown are read without it"
PARTIAL = {k: YOU_TOO for k in ("you_and_allies_in_presence_attack_speed_+%", "you_and_allies_in_presence_cast_speed_+%",
                                "you_and_allies_in_presence_cooldown_speed_+%",
                                "you_and_allies_in_presence_chaos_damage_resistance_%")}
GOLEM = ("golem_damage_+%_per_active_golem_type", "golem_damage_+%_if_summoned_in_past_8_seconds", "golem_maximum_life_+%",
         "golem_life_regeneration_per_minute_%", "golem_attack_and_cast_speed_+%", "golem_physical_damage_reduction_rating",
         "golem_cooldown_recovery_+%", "golems_larger_aggro_radius")
SPIKE_LIFE = ("offering_life_+%", "offerings_cannot_be_damaged_if_created_recently")  # move the score when the enemy's hits reach the spikes
# Stats this score does not read, with the reason (coverage map: missing).
NOT_READ = {
    **{k: ALWAYS_HIT for k in ("minion_accuracy_rating_+%", "allies_in_presence_accuracy_rating", "minion_accuracy_rating_per_10_devotion",
                               "you_and_allies_in_presence_accuracy_rating_+%")},
    **{k: AREA for k in ("minion_skill_area_of_effect_+%", "companion_area_of_effect_+%", "minion_1%_area_of_effect_+%_per_X_player_dexterity",
                         "minion_melee_splash")},
    "offering_area_of_effect_+%": "every minion is taken to be in the area of an offering",
    **{k: MOVEMENT for k in ("minion_movement_speed_+%", "companion_movement_speed_%", "skeleton_movement_speed_+%", "allies_in_presence_movement_speed_+%",
                             "minion_movement_speed_+%_per_50_dex", "minion_movement_speed_+%_if_crit_recently",
                             "active_skill_minion_movement_velocity_+%_final")},
    "harvester_minion_resummon_speed_+%_final": "applies to the minion Sacrifice kills, which another skill makes; the score has one minion skill",
    **{k: "no skill of the client summons a golem (no skill has the GolemMinion type)" for k in GOLEM},
    "base_number_of_spectres_allowed": "the client's MinionType row of spectres names no limit stat and no spectre skill sets the base this adds to",
    **{k: FLAG for k in ("is_resummoning_minion", "base_deal_no_damage", "display_statset_no_hit_damage", "skill_is_command")},
    **{k: DISPLAY for k in ("display_minion_monster_type", "skill_specific_stat_description_mode", "display_statset_hide_usage_stats",
                            "hide_minion_frame", "command_skill_no_command_marker")},
    **{k: COMMAND_FLAG for k in ("command_does_not_interrupt_commanded_skill_if_interrupted", "minions_do_not_move_to_skill_target")},
    **{k: "movement of the player while it uses the skill; no score reads it"
       for k in ("can_perform_skill_while_moving", "movement_speed_+%_final_while_performing_action",
                 "movement_speed_acceleration_+%_per_second_while_performing_action", "movement_speed_while_performing_action_locked_duration_%")},
}

# Stats of a command skill: which of the minion's own effects it makes the minion use (`combat.minion_effects.command_effect`).
COMMAND_SKILL = {"command_minion_skill_index_offset": "Scenario.commands names the command skill"}


def both_speeds(stat):
    """Whether a skill speed stat is for attacks and casts: it counts once for each use, whichever of the two the use is."""
    return "_attack_and_cast_speed_" in stat


def undead(skill):
    return "CreatesUndeadMinion" in skill.types


@dataclass(frozen=True)
class Mods:
    base: minions.Collected  # sums `combat.minions` also uses (field names of its table)
    sums: dict  # field -> total of every read stat, `base` included
    lists: dict  # field -> [values] of the final multipliers
    passed: tuple  # (source, minion side stat, value) rows for the ailment, stun and elemental models
    consumed: tuple  # (source, stat, value)
    skipped: tuple  # (source, stat, value, reason)

    def get(self, field):
        return self.sums.get(field, 0)


_LISTS = frozenset({"damage_final", "group", "taken_final", "life_final", "basic_final", "command_final", "physical_final", "shade_life_final"})
_FLAGS = frozenset({"unholy_might", "gigantic", "onslaught", "cannot_die", "resist_yours", "no_damage", "cannot_be_damaged", "shade_no_expiry", "offering_safe"})
_MAX = frozenset({"last_gasp_ms", "ignite_life_pct"})


def final_percent(values):
    """The whole percent multiplier of a product of "more" values (100 is none), rounded half away from zero, as the client combines them."""
    total = Fraction(100)
    for v in values:
        total = total * (100 + v) / 100
    return int(rnd(total))


def _applies(scope, stat, data, rows, minion_type, skill):
    companion = "Companion" in skill.types
    if scope == "any" or scope == "shade":
        return True
    if scope in ("companion", "companion_text"):
        return companion
    if scope == "undead":
        return undead(skill)
    if scope == "offering":
        return "Offering" in skill.types
    if scope == "zombie":
        return minion_type == "ZombieMinion"
    if scope == "spectre":
        return minion_type == "SpectreMinion"
    found = rows.get(stat) or rows.get(minions.VIRTUAL.get(stat, "virtual_" + stat))
    if found is None:
        raise ValueError(f"{stat}: the client's minion stat map has no row for it")
    return any((not types or minion_type in types) and (companion or not only) for _, types, only in found)


def added(m, facts, share):
    """{type: (low, high)} of the attack damage the parent adds to the minion's hits, times `share`; a type without any is left out."""
    out = {}
    for t in TYPES:
        a, b = m.get(f"added_min_{t}"), m.get(f"added_max_{t}")
        if t == "cold" and m.get("added_cold_life_pct"):
            extra = rnd(Fraction(facts["max_life"] * m.get("added_cold_life_pct"), 100))
            a, b = a + extra, b + extra
        a, b = a * share, b * share
        if a or b:
            out[t] = (a, max(a, b))
    return out


def read(data, model, skill, rows, supports=(), facts=None, conditions=frozenset(), counts=None, level_stats=None):
    """Mods of the raw rows [(source, stat, value)] for a minion of `skill` (a `catalog.minion_stats.Skill`). facts: the build's
    `BUILD_FACTS`; conditions, counts: the declared states and counts; supports: effect ids; level_stats: the skill's stats at its level."""
    counts = dict(counts or {})
    for name in set(conditions) - CONDITIONS:
        raise ValueError(f"unknown condition {name!r} (known: {', '.join(sorted(CONDITIONS))})")
    for name, n in counts.items():
        if name not in COUNTS or type(n) is not int or n < 0:
            raise ValueError(f"counts: {name!r} must be one of {', '.join(sorted(COUNTS))} with a whole number")
    for effect in supports:
        if effect not in model["support_ids"]:
            raise ValueError(f"unknown support {effect!r}")
    support_families.refuse({}, supports)
    known = {**(facts or {}), **counts}
    table = {}
    for parent, targets, types, only in data.stat_map:
        table.setdefault(parent, []).append((targets, types, only))
    sums, lists, passed, consumed, skipped = {}, {}, [], [], []

    def add(field, value):
        if field in _LISTS:
            lists.setdefault(field, []).append(value)
        elif field in _MAX:
            sums[field] = max(sums.get(field, 0), value)
        elif field in _FLAGS:
            sums[field] = max(sums.get(field, 0), int(bool(value)))
        else:
            sums[field] = sums.get(field, 0) + value

    def add_stat(stat, field, value):
        add(field, value)
        if field == "attack_speed_inc" and both_speeds(stat):
            add("cast_speed_inc", value)

    def take(source, stat, value, field, scope, per, need):
        """Adds one stat when its scope, state and count hold; records why not otherwise."""
        if not _applies(scope, stat, data, table, skill.minion_type, skill):
            return skipped.append((source, stat, value, "does not reach this minion (its type or skill)"))
        missing = [n for n in ((need,) if isinstance(need, str) else need or ()) if n not in conditions]
        if missing:
            return skipped.append((source, stat, value, "needs the declared state " + ", ".join(repr(n) for n in missing)))
        if per is not None:
            if per[0] not in known:
                return skipped.append((source, stat, value, f"needs the declared count {per[0]!r}"))
            if field not in ("puppet_effect", "puppet_max"):  # those two scale the declared stacks, once
                # the steps add up before a final multiplies: the text says "for each", and no client function compounds one
                add_stat(stat, field, value * (known[per[0]] // per[1]))
                return consumed.append((source, stat, value))
        add_stat(stat, field, value)
        consumed.append((source, stat, value))

    # 1. the stats `combat.minions` reads, through its own rules
    old = set(minions.FIELDS) | {k for limit, _ in data.minion_types.values() if limit for k in (limit, "base_" + limit)}
    base_rows = [(src, st, v) for src, st, v in rows if st in old]
    for effect in supports:
        base_rows += [(f"support:{effect}", st, v) for st, v in sorted(model["supports"].get(effect, {}).items()) if st in old]
    got = minions.collect(data, [(st, v) for _, st, v in base_rows], skill.minion_type, skill.types, dict(skill.constants))
    for field, total in got.sums:
        sums[field] = sums.get(field, 0) + total
    for row in base_rows:
        if row[1] in got.out_of_scope:
            skipped.append((*row, "does not reach this minion (its type or skill)"))
        else:
            consumed.append(row)
            if minions.FIELDS.get(row[1], ("",))[0] == "attack_speed_inc" and both_speeds(row[1]):
                add("cast_speed_inc", row[2])
    # 2. the rest of the build's stats, then the supports'
    support_rows = [(f"support:{e}", st, v) for e in supports for st, v in sorted(model["supports"].get(e, {}).items()) if st not in old]
    everything = [r for r in rows if r[1] not in old] + support_rows
    for source, stat, value in everything:
        if stat in READS:
            r = READS[stat]
            take(source, stat, value, r.field, r.scope, r.per, r.need)
        elif stat in SUPPORT:
            take(source, stat, value, *SUPPORT[stat], None, None)
        elif stat in SUPPORT_DECLARED:
            take(source, stat, value, *SUPPORT_DECLARED[stat])
        elif stat in PASSED:
            if not _applies("map", stat, data, table, skill.minion_type, skill):
                skipped.append((source, stat, value, "does not reach this minion (its type or skill)"))
                continue
            for targets, _, _ in table[stat]:
                for target in targets:
                    names = IMMOBILISATION if target == "hit_damage_immobilisation_multiplier_+%" else (target,)
                    passed += [(source, name, value) for name in names]
            consumed.append((source, stat, value))
    for per, cap, field in CAPPED:
        found = [(s, st, v) for s, st, v in everything if st in (per, cap)]
        if not found:
            continue
        if "recent_attack_crits" not in known:
            skipped += [(*row, "needs the declared count 'recent_attack_crits'") for row in found]
            continue
        rate, top = (sum(v for _, st, v in found if st == name) for name in (per, cap))
        add(field, min(rate * known["recent_attack_crits"], top))
        consumed += found
    # 3. the skill's own stats
    for stat, value in sorted((level_stats or {}).items()):
        if stat not in SKILL:
            continue
        field, kind = SKILL[stat]
        if kind is minion_own.SKILL_STATS:
            consumed.append((f"skill:{skill.id}", stat, value))
            continue
        if kind in ("strength", "dexterity"):
            if value <= 0:
                raise ValueError(f"{stat}: expected a positive divisor")
            value_ = known[kind] // value
        else:
            value_ = kind if type(kind) is int else value
        add(field, value_)
        consumed.append((f"skill:{skill.id}", stat, value))
    for stat, value in sorted((level_stats or {}).items()):
        if stat in minions.SKILL_MORE:  # the first is one of the finals the client rounds together
            add("group" if stat == minions.SKILL_MORE[0] else "damage_final", value)
            consumed.append((f"skill:{skill.id}", stat, value))
    base = minions.Collected(tuple(sorted((k, v) for k, v in sums.items())), (), got.out_of_scope)
    return Mods(base, sums, lists, tuple(passed), tuple(consumed), tuple(skipped))


def player_rows(rows, conditions, counts, attack, spell, applied=frozenset()):
    """(increased damage of the player's hit, consumed, skipped, sharing) of `PLAYER`. sharing: which minion damage pools also count for the
    player ("minion", "companion"). applied: (source, stat) pairs the ordinary score already counted."""
    total, consumed, skipped, sharing = 0, [], [], set()
    for source, stat, value in rows:
        if stat not in PLAYER:
            continue
        field, need, per = PLAYER[stat]
        if (source, stat) in applied:
            skipped.append((source, stat, value, "already in the player's score (Build.conditions or Build.counts)"))
        elif need is not None and need not in conditions:
            skipped.append((source, stat, value, f"needs the declared state {need!r}"))
        elif per is not None and per not in counts:
            skipped.append((source, stat, value, f"needs the declared count {per!r}"))
        elif (field == "attack_damage" and not attack) or (field == "spell_damage" and not spell):
            skipped.append((source, stat, value, "does not apply to the player's skill"))
        else:
            if field in ("minion_damage", "companion_damage"):
                sharing.add(field.split("_")[0])
            else:
                total += value * (counts[per] if per else 1)
            consumed.append((source, stat, value))
    return total, consumed, skipped, sharing


DECLARED_SUPPORT = "read only as a declared support of the minion skill (Scenario.supports), which is not checked against the build"


def claims():
    """({mod stat: (status, reason)}, {support stat: ...}, {skill stat: ...}) for the coverage map. modeled: `score_minions` reads the stat
    as a number that changes a result of a build; modeled_declared: it does once the scenario declares the state or count the stat names;
    partial: read, but not wholly, or only as a declared support; missing: not read, with the reason. `combat.minion_reach` lowers a claim
    to partial while a minion kind the stat reaches is not scored. The tests change every claimed stat and check a result moves."""
    def row(declared):
        return ("modeled_declared", "the scenario declares the state, the count, the command or the shades it depends on") if declared else ("modeled", "")

    unread = {k: ("missing", why) for k, why in NOT_READ.items()}
    mods = {**unread, **{k: row(r.declared) for k, r in READS.items()},
            **{k: ("modeled", "with the enemy input Scenario.offerings_hit") for k in SPIKE_LIFE}, **{k: ("modeled", "") for k in PASSED},
            **{k: ("modeled_declared", "needs Scenario.enemy_level: the ailment, stun or freeze it scales depends on the monster level")
               for k in LEVEL_BOUND},
            **{k: row(need is not None or per is not None) for k, (_, need, per) in PLAYER.items()},
            **{k: ("partial", why) for k, why in PARTIAL.items()}}
    read_supports = {*SUPPORT, *SUPPORT_DECLARED, *SUPPORT_SHARED, *(k for pair in CAPPED for k in pair[:2])}
    supports = {**unread, **{k: ("partial", DECLARED_SUPPORT) for k in read_supports}}
    return mods, supports, {**unread, **{k: row(field.startswith("shade")) for k, (field, _) in SKILL.items()}, **{k: ("modeled", "") for k in KIND_STATS},
                            **{k: ("modeled_declared", why) for k, why in COMMAND_SKILL.items()}}
