"""Vocabulary and skill and support values of the damaging ailment and damage over time rules (#315, opt-in).

`catalog.ailments` holds the constants and the popup rules and stays as it is (its digests are pinned). This module adds what a
build can change: which client stat plays which part in the client's own formulas (docs/specs/dot-rules.md names the function of
each group), the values of those stats on skills and supports, and four popup rules (Recently, Surpassing, Aggravate, Crimson
Assault). Every stat id must exist in the client's Stats table, and a percent that only a stat's text states must match the text.

A rule is (role, target, limits). limits:
  scope  the stat is read for one kind of skill or for hits with the weapon that carries it
  when   a condition the caller declares (`Scenario.conditions` or `Build.conditions`)
  need   a fact of the build ("dual wielding", "150 Intelligence"), read from the build
  per    (fact, n): the value counts once per n of the fact (whole steps, as the client divides integers)
  each   an expected number of events in the past 4 seconds ("hits", "inflicted"); cap: the most percent it gives
  value  the percent the text of a flag states
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from ..chayula.client import read_files, read_tables
from ..domain.identity import content_hash
from .charge_sources import wording
from .hit_supports import _record, _table
from .skill_conversions import _hits, _stat_ids
from .stat_sets import project_parts
from .typed_damage import build as typed_build

SCHEMA = "catalog.dot_rules/1"
CSD = "Data/StatDescriptions/stat_descriptions.csd"
POPUPS = ("Recently", "Surpassing", "Aggravate", "CrimsonAssault")
IG, BL, PO = ("ignite",), ("bleed",), ("poison",)
ALL = ("ignite", "bleed", "poison")


@dataclass(frozen=True)
class Rule:
    role: str
    target: object = ALL
    scope: str = ""
    when: str = ""
    need: str = ""
    per: tuple = ()
    each: str = ""
    cap: int = 0
    value: int = 0


R = Rule
# More damage that the client multiplies into hits and skill damage over time alike, the factors without a condition (functions: docs/specs/dot-rules.md).
# `support_controlled_destruction_spell_damage_+%_final` is not here: the client divides it out of skill damage over time.
HIT_MORE = {
    "support_faster_attacks_damage_+%_final": R("dot_more", "all"),
    "support_deliberation_damage_+%_final": R("dot_more", "all"),
    "support_long_fuse_detonation_damage_+%_final": R("dot_more", "all"),
    "support_grenade_ballista_damage_+%_final": R("dot_more", "all"),
    "support_decay_damage_+%_final": R("dot_more", "all"),
    "support_slow_cast_spell_damage_+%_final": R("dot_more", "all", scope="spell modifiers"),
    "wand_mod_all_spell_damage_+%_final": R("dot_more", "all", scope="spell modifiers"),
    "foci_mod_all_spell_damage_+%_final": R("dot_more", "all", scope="spell modifiers"),
    "staff_mod_all_spell_damage_+%_final": R("dot_more", "all", scope="spell modifiers"),
    "tornado_shot_projectile_damage_+%_final": R("dot_more", "all", scope="projectile modifiers"),
    "support_advancing_assault_projectile_damage_+%_final": R("dot_more", "all", scope="projectile modifiers"),
    "support_deceleration_projectile_damage_+%_final": R("dot_more", "all", scope="projectile modifiers"),
    "support_brutality_physical_damage_+%_final": R("dot_more", "physical"),
    "support_gem_elemental_damage_+%_final": R("dot_more", "elemental"),
    "support_steel_infusion_elemental_damage_+%_final": R("dot_more", "elemental"),
    "support_attack_skills_elemental_damage_+%_final": R("dot_more", "elemental", scope="attack"),
    "support_fire_and_lightning_damage_+%_final": R("dot_more", ("fire", "lightning")),
    "support_cold_and_fire_damage_+%_final": R("dot_more", ("cold", "fire")),
    "support_cold_and_lightning_damage_+%_final": R("dot_more", ("cold", "lightning")),
}
VOCAB = {
    # chance on hit
    "base_chance_to_ignite_%": R("chance", IG),
    "chance_to_ignite_%": R("chance", IG),
    "chance_to_freeze_shock_ignite_%": R("chance", IG),
    "projectile_ignite_chance_%": R("chance", IG, scope="projectile"),
    "base_chance_to_inflict_bleeding_%": R("chance", BL),
    "bleed_on_hit_with_attacks_%": R("chance", BL, scope="attack"),
    "bleed_on_melee_attack_chance_%": R("chance", BL, scope="melee attack"),
    "local_chance_to_bleed_on_hit_%": R("chance", BL, scope="weapon"),
    "local_chance_to_bleed_on_hit_25%": R("chance", BL, scope="weapon", value=25),
    "local_chance_to_bleed_on_hit_50%": R("chance", BL, scope="weapon", value=50),
    "base_chance_to_poison_on_hit_%": R("chance", PO),
    "chance_to_poison_on_hit_%": R("chance", PO),
    "chance_to_poison_on_hit_with_attacks_%": R("chance", PO, scope="attack"),
    "chance_to_poison_on_melee_hit_%": R("chance", PO, scope="melee attack"),
    "spells_chance_to_poison_on_hit_%": R("chance", PO, scope="spell"),
    "fire_skills_chance_to_poison_on_hit_%": R("chance", PO, scope="fire"),
    "cold_skills_chance_to_poison_on_hit_%": R("chance", PO, scope="cold"),
    "lightning_skills_chance_to_poison_on_hit_%": R("chance", PO, scope="lightning"),
    "chance_to_poison_on_hit_%_per_power_charge": R("chance", PO, per=("Power Charge", 1)),
    "local_poison_on_hit_%": R("chance", PO, scope="weapon"),
    # chance of a critical hit, on top of the chance on hit
    "bleed_on_melee_crit_chance_%": R("chance_crit", BL, scope="melee attack"),
    "bleed_on_crit_%_with_attacks": R("chance_crit", BL, scope="attack"),
    "bleed_on_crit_%_with_spells": R("chance_crit", BL, scope="spell"),
    "local_chance_to_bleed_on_crit_50%": R("chance_crit", BL, scope="weapon", value=50),
    "local_bleed_on_critical_strike_chance_%": R("chance_crit", BL, scope="weapon"),
    "local_poison_on_critical_strike_chance_%": R("chance_crit", PO, scope="weapon"),
    "poison_on_melee_critical_strike_%": R("chance_crit", PO, scope="melee attack"),
    # always, never, and the base chance of the other ailment
    "always_ignite": R("always", IG),
    "spells_always_ignite": R("always", IG, scope="spell"),
    "always_ignite_while_burning": R("always", IG, when="while Burning"),
    "global_bleed_on_hit": R("always", BL),
    "attacks_inflict_bleeding_on_hit": R("always", BL, scope="attack"),
    "physical_spells_inflict_bleed": R("always", BL, scope="physical spell"),
    "local_bleed_on_hit": R("always", BL, scope="weapon"),
    "global_poison_on_hit": R("always", PO),
    "local_poison_on_hit": R("always", PO, scope="weapon"),
    "poison_on_critical_strike": R("always_crit", PO),
    "never_ignite": R("never", IG),
    "cannot_inflict_elemental_ailments": R("never", IG),
    "active_skill_never_freeze_shock_ignite": R("never", IG),
    "cannot_cause_bleeding": R("never", BL),
    "cannot_poison": R("never", PO),
    "never_inflict_damaging_ailments": R("never", ALL),
    "base_deal_no_damage_over_time": R("no_dot", ALL),
    "base_bleed_chance_is_poison_chance_instead": R("swap", BL),
    "base_poison_chance_is_bleed_chance_instead": R("swap", PO),
    # increased and more chance (increased Flammability Magnitude for ignite)
    "ailment_chance_+%": R("chance_inc"),
    "ailment_chance_+%_vs_rare_or_unique_enemy": R("chance_inc", need="rare or unique enemy"),
    "projectile_ailment_chance_+%": R("chance_inc", scope="projectile"),
    "one_handed_attack_ailment_chance_+%": R("chance_inc", scope="one handed attack"),
    "elemental_ailment_chance_+%": R("chance_inc", IG),
    "ignite_chance_+%": R("chance_inc", IG),
    "bleed_chance_+%": R("chance_inc", BL),
    "poison_chance_+%": R("chance_whole", PO),
    "bleed_chance_+%_vs_full_life_enemy": R("chance_inc", BL, when="enemy on Full Life"),
    "support_ignition_chance_to_ignite_+%_final": R("chance_more", IG),
    "active_skill_ignite_chance_+%_final": R("chance_more", IG),
    "support_ailment_cooldown_ailment_chance_+%_final": R("chance_more", ALL),
    "chance_to_ignite_is_doubled": R("chance_double", IG),
    # magnitude
    "ailment_effect_+%": R("magnitude_inc"),
    "ailment_effect_+%_with_skills_that_have_consumed_charges": R("magnitude_inc", when="skill consumed charges"),
    "base_damaging_ailment_effect_+%": R("magnitude_inc"),
    "base_damaging_ailment_effect_+%_per_10_tribute": R("magnitude_inc", per=("Tribute", 10)),
    "spell_ailment_magnitude_+%_per_100_max_life_with_non_channelling_skills":
        R("magnitude_inc", scope="non-channelling spell", per=("maximum Life", 100)),
    "elemental_ailment_magnitude_+%": R("magnitude_inc", IG),
    "spell_elemental_ailment_magnitude_+%": R("magnitude_inc", IG, scope="spell"),
    "base_ignite_effect_+%": R("magnitude_inc", IG),
    "local_ignite_effect_+%": R("magnitude_inc", IG, scope="weapon"),
    "ignite_effect_+%_against_frozen_enemies": R("magnitude_inc", IG, when="enemy Frozen"),
    "ignite_magnitude_+%_against_poisoned_enemies": R("magnitude_inc", IG, when="enemy Poisoned"),
    "base_bleeding_effect_+%": R("magnitude_inc", BL),
    "base_bleeding_effect_+%_if_used_from_readied": R("magnitude_inc", BL, when="while Readied"),
    "bleeding_magnitude_+%_if_consumed_bleeding_recently": R("magnitude_inc", BL, when="consumed Bleeding Recently"),
    "bleeding_magnitude_+%_for_each_time_you_have_hit_recently_up_to_50%": R("magnitude_inc", BL, each="hits", cap=50),
    "bleeding_effect_+%_per_frenzy_charge": R("magnitude_inc", BL, per=("Frenzy Charge", 1)),
    "bleeding_effect_+%_per_endurance_charge": R("magnitude_inc", BL, per=("Endurance Charge", 1)),
    "base_poison_effect_+%": R("magnitude_inc", PO),
    "base_poison_effect_+%_while_poisoned": R("magnitude_inc", PO, when="while Poisoned"),
    "poison_effect_+%_with_spells": R("magnitude_inc", PO, scope="spell"),
    "poison_effect_+%_per_frenzy_charge": R("magnitude_inc", PO, per=("Frenzy Charge", 1)),
    "critical_hit_damaging_ailment_effect_+%": R("magnitude_crit"),
    "critical_hit_ignite_effect_+%": R("magnitude_crit", IG),
    "critical_hit_bleeding_effect_+%": R("magnitude_crit", BL),
    "critical_hit_poison_effect_+%": R("magnitude_crit", PO),
    "active_skill_damaging_ailment_effect_+%_final": R("magnitude_more"),
    "support_swift_affliction_damaging_ailment_effect_+%_final": R("magnitude_more"),
    "active_skill_ignite_effect_+%_final": R("magnitude_more", IG),
    "support_stronger_ignites_ignite_effect_+%_final": R("magnitude_more", IG),
    "support_scouring_flame_ignite_effect_+%_final": R("magnitude_more", IG),
    "unique_bow_ignite_damage_+%_final": R("magnitude_more", IG),
    "ignite_effect_+%_final_against_frozen_enemies": R("magnitude_more", IG, when="enemy Frozen"),
    "active_skill_bleeding_effect_+%_final": R("magnitude_more", BL),
    "support_deep_cuts_bleeding_effect_+%_final": R("magnitude_more", BL),
    "mixed_maladies_bleed_effect_+%_final_vs_poisoned": R("magnitude_more", BL, when="enemy Poisoned"),
    "active_skill_poison_effect_+%_final": R("magnitude_more", PO),
    "support_deadly_poison_poison_effect_+%_final": R("magnitude_more", PO),
    "mixed_maladies_poison_effect_+%_final_vs_bleeding": R("magnitude_more", PO, when="enemy Bleeding"),
    "keystone_crimson_assault": R("crimson_assault", BL),
    # duration
    "base_all_ailment_duration_+%": R("duration_inc"),
    "damaging_ailment_duration_+%": R("duration_inc"),
    "damaging_ailment_duration_+%_per_10_tribute": R("duration_inc", per=("Tribute", 10)),
    "skill_effect_and_damaging_ailment_duration_+%": R("duration_inc"),
    "status_ailments_you_inflict_duration_+%_with_bows": R("duration_inc", scope="bow"),
    "ignite_duration_+%": R("duration_inc", IG),
    "base_elemental_status_ailment_duration_+%": R("duration_inc", IG),
    "fire_ailment_duration_+%": R("duration_inc", IG),
    "ignite_shock_chill_duration_+%": R("duration_inc", IG),
    "base_bleed_duration_+%": R("duration_inc", BL),
    "bleed_duration_per_12_intelligence_+%": R("duration_inc", BL, per=("Int", 12)),
    "base_poison_duration_+%": R("duration_inc", PO),
    "poison_duration_+%_with_over_150_intelligence": R("duration_inc", PO, need="150 Intelligence"),
    "poison_duration_+%_per_power_charge": R("duration_inc", PO, per=("Power Charge", 1)),
    "poison_duration_+%_if_consumed_frenzy_charge_recently": R("duration_inc", PO, when="consumed a Frenzy Charge Recently"),
    "poison_duration_+%_per_poison_applied_recently": R("duration_inc", PO, each="inflicted", cap=100),
    "support_swift_affliction_skill_effect_and_damaging_ailment_duration_+%_final": R("duration_more"),
    "support_unending_ailments_all_ailment_duration_+%_final": R("duration_more"),
    "active_skill_ignite_duration_+%_final": R("duration_more", IG),
    "master_at_arms_ignite_duration_+%_final": R("duration_more", IG),
    "local_blackfire_implicit_ignite_duration_+%_final": R("duration_more", IG, scope="weapon"),
    "unique_volkuurs_clutch_poison_duration_+%_final": R("duration_more", PO),
    "active_skill_poison_duration_+%_final": R("duration_more", PO),
    "pathfinder_poison_duration_+%_final": R("duration_more", PO),
    "support_multi_poison_poison_duration_+%_final": R("duration_more", PO),
    # faster: more damage per second, shorter
    "damaging_ailments_deal_damage_+%_faster": R("faster"),
    "faster_burn_%": R("faster", IG),
    "faster_burn_from_attacks_%": R("faster", IG, scope="attack"),
    "ignites_you_inflict_on_blinded_targets_deal_damage_+%_faster": R("faster", IG, when="enemy Blinded"),
    "ignites_you_inflict_deal_damage_+%_faster_per_ignite_inflicted_recently_up_to_200%":
        R("faster", IG, each="inflicted", cap=200),
    "faster_bleed_%": R("faster", BL),
    "faster_bleed_per_frenzy_charge_%": R("faster", BL, per=("Frenzy Charge", 1)),
    "faster_poison_%": R("faster", PO),
    "faster_poison_%_per_current_rage": R("faster", PO, per=("Rage", 1)),
    # instances held, and chance beyond 100 percent
    "bleeding_stacks_up_to_x_times": R("stacks_set", BL),  # its text also takes away the extra damage of a moving target
    "no_extra_bleeding_damage_while_moving": R("no_moving", BL),
    "number_of_additional_ignites_allowed": R("stacks_add", IG),
    "number_of_additional_poison_stacks": R("stacks_add", PO),
    "number_of_additional_poison_stacks_while_dual_wielding": R("stacks_add", PO, need="dual wielding"),
    "number_of_additional_poison_stacks_if_you_have_at_least_100_tribute": R("stacks_add", PO, need="100 Tribute"),
    "double_number_of_poison_you_can_inflict": R("stacks_double", PO),
    "cannot_poison_enemies_poisoned_by_non_necrotic_poison": R("stacks_one", PO),
    "poisons_you_inflict_can_stack_infintely": R("unlimited", PO),
    "generic_poisons_you_inflict_can_stack_infintely": R("unlimited", PO),
    "poisons_inflicted_with_melee_hits_can_stack_infinitely": R("unlimited", PO, scope="melee attack"),
    "local_hits_with_this_weapon_ignore_poison_limit": R("unlimited", PO, scope="weapon"),
    "chance_to_poison_on_hit_can_apply_multiple_stacks": R("surpass", PO),
    # Aggravated Bleeding
    "aggravate_inflicted_bleeding": R("aggravated", BL),
    "base_aggravate_bleeding_on_attack_hit_chance_%": R("aggravate_hit", BL, scope="attack"),
    "aggravate_bleeding_on_attack_hit_chance_%": R("aggravate_hit", BL, scope="attack"),
    "local_aggravate_bleeding_on_hit_chance_%": R("aggravate_hit", BL, scope="weapon"),
    "aggravate_bleeding_on_attack_crit_chance_%": R("aggravate_crit", BL, scope="attack"),
    # damage that contributes, and the type the ailment deals
    "all_damage_can_ignite": R("can", ("ignite", "all")),
    "all_damage_can_ignite_freeze_shock": R("can", ("ignite", "all")),
    "elemental_damage_can_ignite": R("can", ("ignite", "elemental")),
    "elemental_damage_also_contributes_to_flammability_ignite_chill_freeze_and_shock": R("can", ("ignite", "elemental")),
    "physical_damage_can_ignite_freeze_shock": R("can", ("ignite", "physical")),
    "base_chaos_damage_can_ignite": R("can", ("ignite", "chaos")),
    "chaos_damage_can_ignite_chill_and_shock": R("can", ("ignite", "chaos")),
    "cold_damage_can_ignite": R("can", ("ignite", "cold")),
    "unique_cold_damage_ignites": R("can", ("ignite", "cold")),
    "lightning_damage_can_ignite": R("can", ("ignite", "lightning")),
    "fire_damage_cannot_ignite": R("cannot", ("ignite", "fire")),
    "all_damage_can_poison": R("can", ("poison", "all")),
    "local_all_damage_can_poison": R("can", ("poison", "all"), scope="weapon"),
    "base_fire_damage_can_poison": R("can", ("poison", "fire")),
    "base_cold_damage_can_poison": R("can", ("poison", "cold")),
    "base_lightning_damage_can_poison": R("can", ("poison", "lightning")),
    "physical_damage_cannot_poison": R("cannot", ("poison", "physical")),
    "chaos_damage_cannot_poison": R("cannot", ("poison", "chaos")),
    "non_chaos_damage_cannot_poison": R("cannot", ("poison", "non-chaos")),
    "fire_damage_can_inflict_bleeding": R("can", ("bleed", "fire")),
    "cold_damage_can_inflict_bleeding": R("can", ("bleed", "cold")),
    "chaos_damage_can_inflict_bleeding": R("can", ("bleed", "chaos")),
    "elemental_damage_can_inflict_bleeding": R("can", ("bleed", "elemental")),
    "base_ignite_deals_chaos_instead": R("deals", ("ignite", "chaos")),
    "bleed_damage_applies_as_fire_instead_of_physical": R("deals", ("bleed", "fire")),
    # damage over time of skills: increases, the additive multiplier, more
    "damage_over_time_+%": R("dot_inc", "all"),
    "damage_over_time_+%_per_100_max_life": R("dot_inc", "all", per=("maximum Life", 100)),
    "damage_over_time_+%_while_dual_wielding": R("dot_inc", "all", need="dual wielding"),
    "damage_over_time_+%_while_holding_a_shield": R("dot_inc", "all", need="holding a Shield"),
    "damage_over_time_+%_with_attack_skills": R("dot_inc", "all", scope="attack"),
    "damage_over_time_+%_with_bow_skills": R("dot_inc", "all", scope="bow"),
    "physical_damage_over_time_+%": R("dot_inc", "physical"),
    "physical_damage_over_time_per_10_dexterity_+%": R("dot_inc", "physical", per=("Dex", 10)),
    "fire_damage_over_time_+%": R("dot_inc", "fire"),
    "burn_damage_+%": R("dot_inc", "fire"),
    "burning_damage_+%_if_ignited_an_enemy_recently": R("dot_inc", "fire", when="Ignited an enemy Recently"),
    "cold_damage_over_time_+%": R("dot_inc", "cold"),
    "chaos_damage_over_time_+%": R("dot_inc", "chaos"),
    "damage_+%": R("dot_inc", "all"),
    "physical_damage_+%": R("dot_inc", "physical"),
    "fire_damage_+%": R("dot_inc", "fire"),
    "cold_damage_+%": R("dot_inc", "cold"),
    "lightning_damage_+%": R("dot_inc", "lightning"),
    "chaos_damage_+%": R("dot_inc", "chaos"),
    "elemental_damage_+%": R("dot_inc", "elemental"),
    "spell_damage_+%": R("dot_inc", "all", scope="spell modifiers"),
    "projectile_damage_+%": R("dot_inc", "all", scope="projectile modifiers"),
    "dot_multiplier_+": R("dot_mult", "all"),
    "dot_multiplier_+_with_bow_skills": R("dot_mult", "all", scope="bow"),
    "dot_multiplier_+_while_affected_by_malevolence": R("dot_mult", "all", when="while affected by Malevolence"),
    "physical_dot_multiplier_+": R("dot_mult", "physical"),
    "fire_dot_multiplier_+": R("dot_mult", "fire"),
    "cold_dot_multiplier_+": R("dot_mult", "cold"),
    "lightning_dot_multiplier_+": R("dot_mult", "lightning"),
    "chaos_dot_multiplier_+": R("dot_mult", "chaos"),
    "support_rapid_decay_damage_over_time_+%_final": R("dot_more", "all"),
    "support_acrimony_damage_over_time_+%_final": R("dot_more", "all"),
    "support_derange_damage_over_time_+%_final": R("dot_more", "all"),
    **HIT_MORE,
    # Decay
    "decay_inflicted_+%": R("decay_inc", "decay"),
    "decay_inflicted_+%_per_100_max_life": R("decay_inc", "decay", per=("maximum Life", 100)),
    "support_decay_decay_inflicted_+%_final": R("decay_more", "decay"),
    "base_decay_inflicted_on_hit": R("decay_hit", "decay"),
    "decay_inflicted_on_hit": R("decay_hit", "decay"),
    # Withered
    "withered_magnitude_+%": R("wither_magnitude", "wither"),
    "withered_on_hit_for_4_seconds_%_chance": R("wither_chance", "wither"),
    "withered_on_hit_chance_%": R("wither_chance", "wither"),
    "spells_have_x%_chance_inflict_withered_on_hit": R("wither_chance", "wither", scope="spell"),
    "withered_on_hit_chance_%_for_every_100%_target_ailment_threshold_dealt_as_chaos_damage": R("wither_chaos", "wither"),
    "apply_x_wither_on_hit": R("wither_stacks", "wither"),
    "wither_on_hit_chance_rollovercapped": R("wither_surpass", "wither"),
    "wither_never_expires": R("wither_forever", "wither"),
    "active_skill_withered_base_duration_ms": R("wither_duration", "wither"),
    "support_withered_base_duration_ms": R("wither_duration", "wither"),
    "wither_duration_+%": R("wither_duration_inc", "wither"),
}

# Stats of a skill's own damage over time, and the flags that let spell and projectile modifiers reach it.
SKILL_DOT = {"base_physical_damage_to_deal_per_minute": "physical", "base_fire_damage_to_deal_per_minute": "fire",
             "base_cold_damage_to_deal_per_minute": "cold", "base_lightning_damage_to_deal_per_minute": "lightning",
             "base_chaos_damage_to_deal_per_minute": "chaos"}
SPELL_FLAG = "spell_damage_modifiers_apply_to_skill_dot"
PROJECTILE_FLAG = "projectile_damage_modifiers_apply_to_skill_dot"
DECAY_INFLICT, DECAY_CONSUME = "base_decay_to_inflict_per_minute", "base_decay_to_consume_per_minute"
DECAY_DAMAGE = "base_chaos_damage_to_deal_per_minute_if_target_has_decay"
NO_DECAY = "cannot_inflict_decay"
SKILL_STATS = tuple(SKILL_DOT) + (SPELL_FLAG, PROJECTILE_FLAG, DECAY_INFLICT, DECAY_CONSUME, DECAY_DAMAGE, NO_DECAY)
STATS = tuple(sorted(set(VOCAB) | set(SKILL_STATS)))
# Support stats that change no damage this model or the hit model counts; a support that holds one still counts as read.
NEUTRAL = {
    "skill_enemies_affected_by_non_ailment_damage_over_time_life_regeneration_rate_+%": "life regeneration of the enemy",
    "support_scouring_flame_ignite_art_variation": "art",
    "bleeding_monsters_movement_velocity_+%": "movement speed of the enemy",
}
SKILL_PATTERN = re.compile("^(" + "|".join(re.escape(s) for s in STATS) + ")$")
_PERCENT = re.compile(r"(\d+)% chance")


# The chances 0x27977e0 adds up and multiplies by `poison_chance_+%`; its attack, spell, melee and weapon chances are added afterwards.
POISON_SUM = frozenset({"base_chance_to_poison_on_hit_%", "chance_to_poison_on_hit_%", "chance_to_poison_on_hit_%_per_power_charge",
                        "fire_skills_chance_to_poison_on_hit_%", "cold_skills_chance_to_poison_on_hit_%",
                        "lightning_skills_chance_to_poison_on_hit_%"})


def _rules(popups):
    def one(pattern, name):
        found = re.search(pattern, popups.get(name, ""))
        if not found:
            raise ValueError(f"KeywordPopups {name} no longer states the rule")
        return int(found[1])
    if "cap at 100% chance" not in popups.get("Surpassing", ""):
        raise ValueError("KeywordPopups Surpassing no longer states the 100% cap")
    return {"recently_seconds": one(r"past (\d+) seconds", "Recently"),
            "aggravated_extra_percent": one(r"deal (\d+)% extra damage", "Aggravate"),
            "crimson_assault_duration_seconds": one(r"Duration is (\d+) second", "CrimsonAssault"),
            "crimson_assault_more_percent": one(r"(\d+)% more", "CrimsonAssault"),
            "chance_cap_percent": 100}


def build(stat_ids, csd_text, popups, skills, supports):
    """The snapshot body (pure; `capture` reads the tables)."""
    known = set(stat_ids)
    missing = [s for s in STATS if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    text = {s: wording(csd_text, s) for s in STATS}
    for stat, rule in VOCAB.items():
        if rule.value:
            found = _PERCENT.search(text[stat])
            if not found or int(found[1]) != rule.value:
                raise ValueError(f"{stat}: the text no longer states {rule.value}%")
    return {"schema": SCHEMA, "rules": _rules(popups), "popups": {k: popups[k] for k in POPUPS}, "stats": text,
            "skills": skills, "supports": supports}


def project_skills(tables, levels, parts):
    """Rows {effect_id, level, part, stats}: every stat set (with the primary set's stats on a later part) that holds a vocabulary stat."""
    ids = _stat_ids(tables)
    primary, out = {}, []

    def row(effect_id, level, part, found):
        stats = {}
        for stat, value in found:  # stat values add up; an implicit stat counts 1
            stats[stat] = stats.get(stat, 0) + value
        out.append({"effect_id": effect_id, "level": level, "part": part, "stats": {s: stats[s] for s in sorted(stats)}})
    for lv in levels:
        found = primary[lv["effect_id"], lv["level"]] = _hits(tables, ids, lv["set_row"], lv["stat_level_row"], SKILL_PATTERN)
        if found:
            row(lv["effect_id"], lv["level"], 1, found)
    for p in parts:
        found = _hits(tables, ids, p["set_row"], p["stat_level_row"], SKILL_PATTERN) + primary[p["effect_id"], p["level"]]
        if found:
            row(p["effect_id"], p["level"], p["part"], found)
    return out


def project_supports(tables):
    """{support effect id: types, other restrictions and the full stats of each level} of the supports that hold a vocabulary stat."""
    out = {}
    effects = _table(tables, "GrantedEffects")
    for er, row in enumerate(effects):
        if row.get("IsSupport") is not True:
            continue
        try:
            rec = _record(tables, er)
        except ValueError:
            continue  # the support catalog refuses it for the same reason
        levels = {}
        for lv in rec["levels"]:
            stats = {}
            for stat, value in [*rec["constants"], *lv["float_stats"], *lv["additional_stats"], *((s, 1) for s in rec["implicit"])]:
                stats[stat] = stats.get(stat, 0) + value
            levels[str(lv["level"])] = {s: stats[s] for s in sorted(stats)}
        if any(s in VOCAB for stats in levels.values() for s in stats):
            out[rec["id"]] = {"allowed": rec["allowed"], "excluded": rec["excluded"], "added": rec["added"],
                              "weapons": len(rec["weapons"]), "sets": len(rec["sets"]), "levels": levels}
    return out


def capture(install, tools):
    steam, versions, digest, raw = read_files(install, tools, (CSD,), (("KeywordPopups", ("Id", "Definition")), ("Stats", ("Id",))))
    if raw["contents"].get(CSD) is None:
        raise ValueError(f"{CSD} not found in the client")
    popups = {r["Id"]: r["Definition"] for r in raw["tables"]["KeywordPopups"] if r["Id"] in POPUPS}
    inputs = read_tables(install, tools, typed3=True)
    tables = inputs[-1]["tables"]
    data = typed_build(inputs, "catalog.typed_damage/3")
    body = build([r["Id"] for r in raw["tables"]["Stats"]], raw["contents"][CSD], popups,
                 project_skills(tables, data["levels"], project_parts(tables, data["levels"])), project_supports(tables))
    return {**body, "sources": {"steam_build": steam, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                                "bundles": raw["bundles"], "typed": data["sources"]}}


def load(snapshot, digest):
    """The validated snapshot with `skills` as {(effect id, level, part): {stat: value}}."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or sorted(snapshot.get("stats", ())) != sorted(STATS)):
        raise ValueError("invalid or stale damage over time rules snapshot")
    skills = {}
    for r in snapshot["skills"]:
        key = r["effect_id"], r["level"], r["part"]
        if key in skills or any(type(v) is not int or s not in STATS for s, v in r["stats"].items()):
            raise ValueError("malformed damage over time skill row")
        skills[key] = r["stats"]
    return {**snapshot, "skills": skills}


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["skills"]), "skill rows", len(snap["supports"]), "supports", content_hash(snap))


if __name__ == "__main__":
    main()
