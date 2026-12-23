"""Elemental ailment rules read from the client: shock, chill, freeze, electrocute (#344).

What the client holds, and where:
* GameConstants: `ShockChanceMultiplier` 25 (1 percent per 4 percent of the Ailment Threshold), `BaseShockMagnitude` 20,
  `ChillEffectMultiplier` 100, `ChillMaxEffect` 50, durations (`BaseShockDuration` 8, `BaseChillDuration` 8, `FreezeDuration` 4,
  `ElectrocuteDuration` 5000 milliseconds; the player values for the first three), `FreezeDamageScale` 2.1,
  `ElectrocuteDamageScale` 1.7, `DrenchedShockChanceMultiplier` 50, `DrenchedFreezeBuildupMultiplier` 25,
  `ElectrifiedImpaleAOEMoreElectrocutionBuildup` 800, `AilmentChanceExponent` 1, `PlayerAilmentThresholdLifeFactor` 0.5, and the
  threshold modifier each Freeze or Electrocute leaves: `FreezeThresholdModifier` 500 percent for `FreezeModifierDuration` 14 s,
  `ElectrocuteThresholdModifier` 500 percent for `ElectrocuteModifierDuration` 15 s (used by `combat.poise_bar`);
* KeywordPopups: Shock, Chill, Freeze, Electrocute, Frozen, Drenched, PrimedFreeze, PrimedElectrocution, AilmentThreshold,
  AilmentApplication, ElectrifiedImpale. Their numbers are parsed and must equal the constants (a mismatch refuses the snapshot);
* BuffDefinitions: the rows `shocked`, `chilled`, `frozen`, `additional_shock`, `additional_chill`, `electrocuted_enemy_damage_taken`
  (granted stats and merge mode as numbers);
* DefaultMonsterStats: `AilmentThreshold` (divides shock chance and chill) and `PoiseThreshold` (divides the freeze and electrocute
  buildup) per monster level;
* Monster.ot and Character.ot: the poise decay (`poise_decay_delay_ms`, `poise_decay_%_per_second`) and the poise threshold per
  additional player; the monster rarity modifiers: more poise threshold, and more of it per additional player;
* the stat ids this model reads (build side `VOCAB`, player side `SELF_VOCAB`). Each must exist in the Stats table; the English
  text of `stat_descriptions.csd` is kept;
* the skills' own stat sets: every build side stat a skill level or part holds.
What the client does not hold: the ratio of a hit to the threshold for the buildup (the server sends it as one byte), the value a second
Shock or Chill gets (it holds how two add up or multiply), the base maximum of the Shock magnitude as a number of its own (derived). See
docs/specs/elemental-ailments.md.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files, read_tables
from ..domain.identity import content_hash
from .charge_sources import wording
from .skill_conversions import _hits, _stat_ids
from .stat_sets import project_parts
from .stun import CHARACTER_OT, MONSTER_OT, RARITIES, RARITY_STAT, parse_ot
from .typed_damage import build as typed_build

SCHEMA = "catalog.elemental_ailments/2"
OT_DECAY = ("poise_decay_delay_ms", "poise_decay_%_per_second")
PLAYERS_STAT = "poise_threshold_+%_final_per_additional_player"
# Poise threshold per additional player of a rarity: monster modifiers, added to the base value in Monster.ot.
RARITY_PLAYERS = {"magic": "MonsterMagic11", "rare": "MonsterRare12", "unique": "MonsterUnique10"}
CSD = "Data/StatDescriptions/stat_descriptions.csd"
CONSTANTS = ("ShockChanceMultiplier", "MiscAilmentChanceMultiplier", "AilmentChanceExponent", "BaseShockMagnitude",
             "ChillEffectMultiplier", "ChillMaxEffect", "DrenchedShockChanceMultiplier", "DrenchedFreezeBuildupMultiplier",
             "BaseChillDuration", "BaseChillDurationPlayer", "BaseShockDuration", "BaseShockDurationPlayer", "FreezeDuration",
             "FreezeDurationPlayer", "FreezeDamageScale", "FreezeDamageScalePlayer", "FreezeThresholdModifier",
             "FreezeModifierDuration", "ElectrocuteDuration", "ElectrocuteDurationPlayer", "ElectrocuteDamageScale",
             "ElectrocuteThresholdModifier", "ElectrocuteModifierDuration", "ElectrifiedImpaleAOEMoreElectrocutionBuildup",
             "PlayerAilmentThresholdLifeFactor")
POPUPS = ("Shock", "Chill", "Freeze", "Electrocute", "Frozen", "Drenched", "PrimedFreeze", "PrimedElectrocution",
          "AilmentThreshold", "AilmentApplication", "ElectrifiedImpale", "Debuff", "Slow", "Consume", "Jolt")
BUFFS = ("shocked", "chilled", "frozen", "additional_shock", "additional_chill", "electrocuted_enemy_damage_taken")
TABLES = (("GameConstants", ("Id", "Value", "Divisor")),
          ("KeywordPopups", ("Id", "Term", "Definition")),
          ("BuffDefinitions", ("Id", "Description", "MergeMode", "BuffLimit", "Stats", "Stats2", "ConditionStats")),
          ("DefaultMonsterStats", ("DisplayLevel", "AilmentThreshold", "PoiseThreshold")),
          ("Mods", ("Id", "Stat1", "Stat2", "Stat3", "Stat4", "Stat1Value", "Stat2Value", "Stat3Value", "Stat4Value")),
          ("Stats", ("Id",)))

# Engine vocabulary: what each client stat id means to the model. Roles:
#   chance_base (flat shock chance added before the increases), chance_inc (increased chance to shock, or buildup), chance_more (a final
#   multiplier of the chance), damage_more (the shock chance is worked out as though the hit dealt more damage), always (the ailment
#   always applies), never (the ailment never applies), freeze_chance (chance that a hit freezes outright), effect_inc and effect_more
#   (magnitude), effect_inc_crit (magnitude of critical hits), min_effect (a floor on the magnitude), duration_inc, duration_more,
#   buildup_inc, buildup_more, can (a damage type that contributes), enable (electrocute buildup is allowed from the damage),
#   max_add (added to the maximum Shock magnitude; SHOCK_MAXIMUM_FLAGS: a flag's fixed amount), max_override (replaces the maximum Chill
#   magnitude), second (two instances of the build's ailment count), primed (applies the state to Primed enemies), full_percent (percent of
#   the bar at which the state is applied), consume (hits consume it), consume_more (final damage of a hit that consumes it; for Shock per 5
#   percent of its magnitude), consumptions (more consumptions of one Freeze),
#   taken (increased damage taken while the enemy has the ailment), taken_magnitude (the enemy takes damage increased by the magnitude).
# SCOPE limits a stat to a hit kind, LOCAL to the worn weapon, CONDITION names a condition the scenario must declare.
_E = ("shock", "chill")
_B = ("shock", "freeze", "electrocute")
_ALL = ("shock", "chill", "freeze", "electrocute")
VOCAB = {
    "base_chance_to_shock_%": ("chance_base", "shock"),
    "base_chance_to_freeze_%": ("freeze_chance", "freeze"),
    "shock_chance_+%": ("chance_inc", ("shock",)),
    "ailment_chance_+%": ("chance_inc", ("shock",)),
    "projectile_ailment_chance_+%": ("chance_inc", ("shock",)),
    "one_handed_attack_ailment_chance_+%": ("chance_inc", ("shock",)),
    "quarterstaff_shock_chance_+%": ("chance_inc", ("shock",)),
    "ailment_chance_+%_vs_rare_or_unique_enemy": ("chance_inc", ("shock",)),
    "elemental_ailment_chance_+%": ("chance_inc", _B),
    "elemental_ailment_chance_+%_if_youve_shapeshifted_to_animal_recently": ("chance_inc", _B),
    "projectile_shock_chance_%": ("chance_base", "shock"),
    "projectile_freeze_chance_%": ("freeze_chance", "freeze"),
    "active_skill_shock_chance_+%_final": ("chance_more", ("shock",)),
    "support_ailment_cooldown_ailment_chance_+%_final": ("chance_more", ("shock",)),
    "support_conduction_chance_to_shock_+%_final": ("chance_more", ("shock",)),
    "support_innervate_chance_to_shock_+%_final": ("chance_more", ("shock",)),
    "support_lasting_shock_chance_to_shock_+%_final": ("chance_more", ("shock",)),
    "active_skill_shock_as_though_damage_+%_final": ("damage_more", ("shock",)),
    "local_hits_with_this_weapon_shock_as_though_damage_+%_final": ("damage_more", ("shock",)),
    "always_shock": ("always", "shock"),
    "never_shock": ("never", ("shock",)),
    "never_freeze": ("never", ("freeze",)),
    "active_skill_never_freeze_shock_ignite": ("never", ("shock", "freeze")),
    "never_freeze_or_chill": ("never", ("freeze", "chill")),
    "cannot_inflict_elemental_ailments": ("never", _ALL),
    "shock_effect_+%": ("effect_inc", ("shock",)),
    "lightning_ailment_effect_+%": ("effect_inc", ("shock",)),
    "chill_effect_+%": ("effect_inc", ("chill",)),
    "cold_ailment_effect_+%": ("effect_inc", ("chill",)),
    "base_debuff_slow_magnitude_+%": ("effect_inc", ("chill",)),
    "ailment_effect_+%": ("effect_inc", _E),
    "non_damaging_ailment_effect_+%": ("effect_inc", _E),
    "elemental_ailment_magnitude_+%": ("effect_inc", _E),
    "non_damaging_ailment_effect_+%_with_critical_strikes": ("effect_inc_crit", _E),
    "spell_elemental_ailment_magnitude_+%": ("effect_inc", _E),
    "active_skill_shock_effect_+%_final": ("effect_more", ("shock",)),
    "stormweaver_shock_effect_+%_final": ("effect_more", ("shock",)),
    "stormweaver_chill_effect_+%_final": ("effect_more", ("chill",)),
    "support_winterblast_chill_effect_+%_final": ("effect_more", ("chill",)),
    "ranger_hidden_ascendancy_non_damaging_elemental_ailment_effect_+%_final": ("effect_more", _E),
    "active_skill_chill_effect_+%_final": ("effect_more", ("chill",)),
    "shock_minimum_damage_taken_increase_%": ("min_effect", "shock"),
    "chill_minimum_slow_%": ("min_effect", "chill"),
    "shock_duration_+%": ("duration_inc", ("shock",)),
    "chill_duration_+%": ("duration_inc", ("chill",)),
    "freeze_duration_+%": ("duration_inc", ("freeze",)),
    "electrocute_duration_+%": ("duration_inc", ("electrocute",)),
    "chill_and_freeze_duration_+%": ("duration_inc", ("chill", "freeze")),
    "ignite_shock_chill_duration_+%": ("duration_inc", ("shock", "chill")),
    "cold_ailment_duration_+%": ("duration_inc", ("chill", "freeze")),
    "lightning_ailment_duration_+%": ("duration_inc", ("shock", "electrocute")),
    "base_elemental_status_ailment_duration_+%": ("duration_inc", _ALL),
    "base_all_ailment_duration_+%": ("duration_inc", _ALL),
    "ailment_duration_+%_vs_exposed": ("duration_inc", _ALL),
    "ailment_duration_+%_vs_beasts": ("duration_inc", _ALL),
    "active_skill_electrocute_duration_+%_final": ("duration_more", ("electrocute",)),
    "active_skill_shock_duration_+%_final": ("duration_more", ("shock",)),
    "active_skill_chill_duration_+%_final": ("duration_more", ("chill",)),
    "active_skill_freeze_duration_+%_final": ("duration_more", ("freeze",)),
    "unique_dagger_freeze_duration_+%_final": ("duration_more", ("freeze",)),
    "support_pure_shock_shock_duration_+%_final": ("duration_more", ("shock",)),
    "support_unending_ailments_all_ailment_duration_+%_final": ("duration_more", _ALL),
    "hit_damage_immobilisation_multiplier_+%": ("buildup_inc", ("freeze", "electrocute")),
    "hit_damage_freeze_multiplier_+%": ("buildup_inc", ("freeze",)),
    "quarterstaff_hit_damage_freeze_multiplier_+%": ("buildup_inc", ("freeze",)),
    "fragment_skill_hit_damage_freeze_multiplier_+%": ("buildup_inc", ("freeze",)),
    "hit_damage_freeze_multiplier_+%_with_empowered_attacks": ("buildup_inc", ("freeze",)),
    "hit_damage_electrocute_multiplier_+%": ("buildup_inc", ("electrocute",)),
    "active_skill_hit_damage_freeze_multiplier_+%_final": ("buildup_more", ("freeze",)),
    "helmet_mod_freeze_as_though_damage_+%_final": ("buildup_more", ("freeze",)),
    "support_hypothermia_hit_damage_freeze_multiplier_+%_final": ("buildup_more", ("freeze",)),
    "support_ice_bite_hit_damage_freeze_multiplier_+%_final": ("buildup_more", ("freeze",)),
    "active_skill_electrocutes_as_though_dealt_damage_+%_final": ("buildup_more", ("electrocute",)),
    "all_damage_can_electrocute": ("enable", "all"),
    "local_all_damage_can_electrocute": ("enable", "all"),
    "base_lightning_damage_can_electrocute": ("enable", "lightning"),
    "electrocuted_enemy_damage_taken_+%": ("taken", ("electrocute",)),
    "frozen_monsters_take_increased_damage": ("taken", ("freeze",)),
    "enemies_chilled_by_hits_take_damage_increased_by_chill_effect": ("taken_magnitude", ("chill",)),
    "shock_maximum_magnitude_+": ("max_add", "shock"),
    "shock_maximum_magnitude_is_60%": ("max_add", "shock"),
    "unique_voltaxic_rift_shock_maximum_magnitude_override": ("max_add", "shock"),
    "elementalist_chill_maximum_magnitude_override": ("max_override", "chill"),
    "freezing_bolt_chill_maximum_magnitude_override": ("max_override", "chill"),
    "can_apply_additional_shock": ("second", ("shock",)),
    "can_apply_additional_chill": ("second", ("chill",)),
    "has_freeze_cull": ("primed", ("freeze",)),
    "active_skill_can_overload": ("primed", ("electrocute",)),
    "crowd_control_effects_are_triggered_at_%_poise_threshold_instead": ("full_percent", ("freeze", "electrocute")),
    "freeze_consumptions_+": ("consumptions", ("freeze",)),
    "freeze_consumptions_+_vs_rare_enemies": ("consumptions", ("freeze",)),
    "freeze_consumptions_+_vs_unique_enemies": ("consumptions", ("freeze",)),
    "base_consume_enemy_freeze_on_hit": ("consume", ("freeze",)),
    "base_consume_enemy_shock_on_hit": ("consume", ("shock",)),
    "active_skill_consume_enemy_freeze_to_gain_damage_+%_final": ("consume_more", "freeze"),
    "support_active_skill_consume_enemy_freeze_to_gain_damage_+%_final": ("consume_more", "freeze"),
    "consume_enemy_shock_to_gain_damage_+%_final_per_5%_increased_damage_taken_from_shock": ("consume_more", "shock"),
    "lightning_conduit_damage_+%_final_per_5%_increased_damage_taken_from_shock": ("consume_more", "shock"),
    "all_damage_can_shock": ("can", ("shock", "all")),
    "fire_damage_can_shock": ("can", ("shock", "fire")),
    "cold_damage_can_shock": ("can", ("shock", "cold")),
    "physical_damage_can_shock": ("can", ("shock", "physical")),
    "chaos_damage_can_shock": ("can", ("shock", "chaos")),
    "elemental_damage_can_shock": ("can", ("shock", "elemental")),
    "all_damage_can_chill": ("can", ("chill", "all")),
    "physical_damage_can_chill": ("can", ("chill", "physical")),
    "fire_damage_can_chill": ("can", ("chill", "fire")),
    "lightning_damage_can_chill": ("can", ("chill", "lightning")),
    "chaos_damage_can_chill": ("can", ("chill", "chaos")),
    "all_damage_can_freeze": ("can", ("freeze", "all")),
    "physical_damage_can_freeze": ("can", ("freeze", "physical")),
    "fire_damage_can_freeze": ("can", ("freeze", "fire")),
    "lightning_damage_can_freeze": ("can", ("freeze", "lightning")),
    "chaos_damage_can_freeze": ("can", ("freeze", "chaos")),
    "elemental_damage_can_freeze": ("can", ("freeze", "elemental")),
}
SCOPE = {
    "projectile_ailment_chance_+%": "projectile",
    "projectile_shock_chance_%": "projectile",
    "projectile_freeze_chance_%": "projectile",
    "spell_elemental_ailment_magnitude_+%": "spell",
    "one_handed_attack_ailment_chance_+%": "one_handed_attack",
    "quarterstaff_shock_chance_+%": "quarterstaff",
    "quarterstaff_hit_damage_freeze_multiplier_+%": "quarterstaff",
    "fragment_skill_hit_damage_freeze_multiplier_+%": "fragment",
    "ailment_chance_+%_vs_rare_or_unique_enemy": "rare_or_unique",
    "freeze_consumptions_+_vs_rare_enemies": "rare",
    "freeze_consumptions_+_vs_unique_enemies": "unique",
}
SHOCK_MAXIMUM_FLAGS = {"shock_maximum_magnitude_is_60%": 10, "unique_voltaxic_rift_shock_maximum_magnitude_override": 40}  # executable, 0x27cba80
LOCAL = frozenset({"local_all_damage_can_electrocute", "local_hits_with_this_weapon_shock_as_though_damage_+%_final"})
CONDITION = {
    "elemental_ailment_chance_+%_if_youve_shapeshifted_to_animal_recently": "shapeshifted_to_animal_recently",
    "ailment_duration_+%_vs_exposed": "enemy_exposed",
    "ailment_duration_+%_vs_beasts": "enemy_beast",
    "hit_damage_freeze_multiplier_+%_with_empowered_attacks": "empowered",
}
# Read for a part of what they do, or for some skills only: {stat id: what is missing}. The stats of the build that Ignite, Bleeding and Poison
# share are not here: `combat.dot_rules` reads that side, and its claims need this model's too (`ALSO_ELEMENTAL`).
_SLOWS = "read for Chill; the other Slows are not modelled"
_IGNITE = "read for Shock, Chill and Freeze on the player; the Ignite side is not read here"
_KINDS = {"projectile": "projectiles", "spell": "spells", "fragment": "fragment skills", "quarterstaff": "quarterstaff attacks",
          "one_handed_attack": "one-handed attacks"}
_CONSUMES = "read for the damage of a consuming hit and the time the Freeze or Shock lasts; what else a skill gains by consuming is not read"
_SECOND = ("read as two of the skill's own {0}s with their own magnitudes; the value the buff `additional_{1}` gets is in no readable table and no "
           "client code reads the stat")
PARTIAL = {
    "can_apply_additional_shock": _SECOND.format("Shock", "shock"), "can_apply_additional_chill": _SECOND.format("Chill", "chill"),
    **{s: f"read only for: {_KINDS[k]}" for s, k in SCOPE.items() if k in _KINDS},
    **{s: _CONSUMES for s, (role, _) in VOCAB.items() if role in ("consume", "consumptions")},
    "has_freeze_cull": "read for the skill's own Freeze buildup; a skill that builds none cannot use another skill's",
    "active_skill_consume_enemy_freeze_to_gain_damage_+%_final": "read for a Freeze of the skill or a declared one, but the hit model refuses the stat "
                                                                 "set that holds it (Glacial Cascade's second)",
    "active_skill_can_overload": "read for the skill's own Electrocute buildup; a skill that builds none cannot use another skill's",
    "crowd_control_effects_are_triggered_at_%_poise_threshold_instead": "read for Freeze and Electrocute; not for Heavy Stun and Pin",
    "base_debuff_slow_magnitude_+%": _SLOWS, "base_slow_potency_+%": _SLOWS, "slows_have_no_potency_on_you": _SLOWS,
    **{s: _IGNITE for s in ("ailment_threshold_+%", "ailment_threshold_+", "add_%_maximum_energy_shield_to_ailment_threshold",
                            "avoid_all_elemental_status_%", "self_elemental_status_duration_-%", "base_all_ailment_duration_on_self_+%")},
    "stun_and_ailment_threshold_+": "read for Shock, Chill and Freeze; the Stun and Ignite sides are not read here",
    "hit_damage_immobilisation_multiplier_+%": "read for Freeze and Electrocute; Heavy Stun and Pin are in the stun model",
}
# Read whole once the scenario declares the Freeze or Shock another skill of the player supplies (or the skill applies it itself).
DECLARED = {s: "the Freeze or Shock the hits consume is the skill's own or a declared one of another skill (supplied)"
            for s, (role, _) in VOCAB.items() if role == "consume_more" and s not in PARTIAL}
# The player side: what the enemy's hits do to the player. Roles: threshold_inc, threshold_add, threshold_es (percent of maximum Energy
# Shield added), chance (added to the chance per hit), avoid, immune, duration_less, duration_inc, effect_inc, potency (Slowing
# Potency), no_potency, reversed (the Chill speeds the player up).
_S = ("shock", "chill", "freeze")
SELF_VOCAB = {
    "ailment_threshold_+%": ("threshold_inc", _S),
    "ailment_threshold_+": ("threshold_add", _S),
    "stun_and_ailment_threshold_+": ("threshold_add", _S),
    "add_%_maximum_energy_shield_to_ailment_threshold": ("threshold_es", _S),
    "freeze_threshold_+%": ("threshold_inc", ("freeze",)),
    "freeze_threshold_+": ("threshold_add", ("freeze",)),
    "add_%_maximum_energy_shield_to_freeze_threshold": ("threshold_es", ("freeze",)),
    "chance_to_be_shocked_%": ("chance", ("shock",)),
    "base_avoid_shock_%": ("avoid", ("shock",)),
    "base_avoid_chill_%": ("avoid", ("chill",)),
    "base_avoid_freeze_%": ("avoid", ("freeze",)),
    "avoid_all_elemental_status_%": ("avoid", _S),
    "base_cannot_be_shocked": ("immune", ("shock",)),
    "base_cannot_be_chilled": ("immune", ("chill",)),
    "base_cannot_be_frozen": ("immune", ("freeze",)),
    "base_cannot_be_chilled_or_frozen": ("immune", ("chill", "freeze")),
    "immune_to_shock": ("immune", ("shock",)),
    "immune_to_chill": ("immune", ("chill",)),
    "immune_to_freeze": ("immune", ("freeze",)),
    "unaffected_by_shock": ("immune", ("shock",)),
    "unaffected_by_chill": ("immune", ("chill",)),
    "base_self_shock_duration_-%": ("duration_less", ("shock",)),
    "base_self_chill_duration_-%": ("duration_less", ("chill",)),
    "base_self_freeze_duration_-%": ("duration_less", ("freeze",)),
    "self_elemental_status_duration_-%": ("duration_less", _S),
    "base_all_ailment_duration_on_self_+%": ("duration_inc", _S),
    "shocked_effect_on_self_+%": ("effect_inc", ("shock",)),
    "chill_effectiveness_on_self_+%": ("effect_inc", ("chill",)),
    "shocked_chilled_effect_on_self_+%": ("effect_inc", _E),
    "cold_ailment_effect_on_self_+%": ("effect_inc", ("chill",)),
    "lightning_ailment_effect_on_self_+%": ("effect_inc", ("shock",)),
    "non_damaging_ailment_effect_+%_on_self": ("effect_inc", _E),
    "base_slow_potency_+%": ("potency", ("chill",)),
    "slows_have_no_potency_on_you": ("no_potency", ("chill",)),
    "chill_effect_is_reversed": ("reversed", ("chill",)),
}
# Stats the client names whose value or rule it does not state in a readable form. Read, reported as not modelled with the reason.
UNMODELLED = {
    "freeze_buildup_+%_if_chilled": "only the buff `winterblast_freeze_buildup` grants it, without a value in a readable table; the "
                                    "executable adds it to the target's freeze threshold, so its sign is not settled either",
}
STATS = tuple(sorted(set(VOCAB) | set(SELF_VOCAB) | set(UNMODELLED)))
SKILL_STATS = tuple(sorted((set(VOCAB) | set(UNMODELLED)) - LOCAL))


def _nums(pattern, text, what, count=1):
    m = re.search(pattern, text, re.S)
    if not m:
        raise ValueError(f"popup text lacks {what}")
    return tuple(int(g) for g in m.groups()) if count > 1 else int(m.group(1))


def rules_from_text(popups):
    """The numbers the popups state."""
    sh, ch, fr, el = popups["Shock"], popups["Chill"], popups["Freeze"], popups["Electrocute"]
    out = {
        "shock_percent": _nums(r"take (\d+)% increased damage", sh, "shock magnitude"),
        "shock_percent_per_hit_share": _nums(r"1% chance to Shock for every (\d+)% of the target's", sh, "shock chance share"),
        "shock_duration_player": _nums(r"lasts (\d+) seconds on players", sh, "shock duration"),
        "shock_duration_other": _nums(r"or (\d+) seconds on non-players", sh, "shock duration"),
        "chill_duration_player": _nums(r"lasts (\d+) seconds on players", ch, "chill duration"),
        "chill_duration_other": _nums(r"or (\d+) seconds on non-players", ch, "chill duration"),
        "chill_minimum_percent": _nums(r"minimum of (\d+)%", ch, "chill minimum"),
        "chill_maximum_percent": _nums(r"default maximum of (\d+)%", ch, "chill maximum"),
        "freeze_duration_other": _nums(r"lasts (\d+) seconds on non-players", fr, "freeze duration"),
        "freeze_duration_player": _nums(r"and (\d+) seconds on players", fr, "freeze duration"),
        "freeze_extra_consumes_rare": _nums(r"(\d+) additional time from \[Rarity\|Rare\]", fr, "freeze consumes"),
        "freeze_extra_consumes_unique": _nums(r"(\d+) additional times from \[Rarity\|Unique\]", fr, "freeze consumes"),
        "electrocute_duration": _nums(r"lasts (\d+) seconds by default", el, "electrocute duration"),
        "electrocute_extra_consumes_rare": _nums(r"(\d+) additional time from \[Rarity\|Rare\]", el, "electrocute consumes"),
        "electrocute_extra_consumes_unique": _nums(r"(\d+) additional times from \[Rarity\|Unique\]", el, "electrocute consumes"),
        "drenched_shock_more_percent": _nums(r"have (\d+)% more chance to", popups["Drenched"], "drenched shock"),
        "drenched_freeze_more_percent": _nums(r"and (\d+)% more \[Freeze\] buildup", popups["Drenched"], "drenched freeze"),
        "electrified_explosion_percent": _nums(r"equal to (\d+)% of the stored damage", popups["ElectrifiedImpale"],
                                               "explosion share"),
    }
    sl = popups["Slow"]
    out.update({
        "slow_less_magic_percent": _nums(r"(\d+)% less Slow effect on Magic", sl, "slow magic"),
        "slow_less_rare_percent": _nums(r"(\d+)% less Slow effect on Rare", sl, "slow rare"),
        "slow_less_unique_percent": _nums(r"(\d+)% less Slow effect on Unique", sl, "slow unique"),
        "slow_less_per_extra_player_percent": _nums(r"have (\d+)% less effect on all monsters for each player", sl, "slow players"),
        "slow_floor_percent_of_base_speed": _nums(r"below (\d+)% of their base speed", sl, "slow floor"),
        "consume_immunity_s": _nums(r"immune to that \[Debuff\] for (\d+) second", popups["Consume"], "consume immunity"),
        "jolt_lightning_taken_percent": _nums(r"by the target by (\d+)%", popups["Jolt"], "jolt"),
    })
    prime = {}
    for key in ("PrimedFreeze", "PrimedElectrocution"):
        prime[key] = _nums(r"at least (\d+)% .*? Primed at (\d+)% buildup, Rare at (\d+)%, and Unique at (\d+)%", popups[key],
                           key, 4)
    out["primed_percent"] = {k: list(v) for k, v in prime.items()}
    if not ("Unless otherwise stated" in popups["Debuff"] and "strongest effect applies" in popups["Debuff"]):
        raise ValueError("the Debuff popup no longer states the strongest-only default")
    return out


def build(constants, popups, buffs, thresholds, poise, stat_ids, csd_text, merge_modes=None, *, ot, rarity, players, skills=()):
    """The snapshot body (pure; `capture` reads the tables). constants: {id: (value, divisor)}; ot: {"monster": {stat: value}, "character":
    ...} with `OT_DECAY` (and `PLAYERS_STAT` for the monster); rarity: {rarity: percent more poise threshold}; players: {rarity: percent
    per additional player, added to the monster value}; skills: `skill_rows`."""
    known = set(stat_ids)
    missing = [s for s in (*STATS, *OT_DECAY, PLAYERS_STAT, RARITY_STAT) if s not in known]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    for name in CONSTANTS:
        if name not in constants:
            raise ValueError(f"GameConstants lacks {name}")
    r = rules_from_text(popups)
    c = {k: (constants[k][0] // constants[k][1] if constants[k][0] % constants[k][1] == 0 else constants[k][0] / constants[k][1])
         for k in constants}
    # ElectrocuteDuration is stored in milliseconds with divisor 1 (FreezeDuration is 4000 with divisor 1000).
    if c["ElectrocuteDuration"] % 1000:
        raise ValueError("ElectrocuteDuration is not whole seconds in milliseconds")
    if c["AilmentChanceExponent"] != 1:
        raise ValueError("AilmentChanceExponent is not 1: the chance is no longer linear in the damage")
    for who, wanted in (("monster", (*OT_DECAY, PLAYERS_STAT)), ("character", OT_DECAY)):
        lacking = [x for x in wanted if x not in ot[who]]
        if lacking:
            raise ValueError(f"the {who} object file lacks " + ", ".join(lacking))
    if sorted(rarity) != sorted(RARITIES) or sorted(players) != sorted(RARITIES):
        raise ValueError("a monster rarity lacks its poise threshold modifiers")
    checks = (("shock_percent", c["BaseShockMagnitude"]), ("shock_duration_player", c["BaseShockDurationPlayer"]),
              ("shock_duration_other", c["BaseShockDuration"]), ("chill_duration_player", c["BaseChillDurationPlayer"]),
              ("chill_duration_other", c["BaseChillDuration"]), ("chill_maximum_percent", c["ChillMaxEffect"]),
              ("freeze_duration_other", c["FreezeDuration"]), ("freeze_duration_player", c["FreezeDurationPlayer"]),
              ("electrocute_duration", c["ElectrocuteDuration"] // 1000),
              ("drenched_shock_more_percent", c["DrenchedShockChanceMultiplier"]),
              ("drenched_freeze_more_percent", c["DrenchedFreezeBuildupMultiplier"]))
    for key, value in checks:
        if r[key] != value:
            raise ValueError(f"{key} in the popup differs from the constant")
    if r["shock_percent_per_hit_share"] * c["ShockChanceMultiplier"] != 100:
        raise ValueError("the shock chance share differs from ShockChanceMultiplier")
    if r["chill_minimum_percent"] > r["chill_maximum_percent"]:
        raise ValueError("chill minimum above maximum")
    if not (len(thresholds) == len(poise) and len(thresholds)):
        raise ValueError("monster threshold tables differ in length")
    return {"schema": SCHEMA, "constants": {k: c[k] for k in sorted(c)}, "rules": r,
            "popups": {k: popups[k] for k in sorted(popups)}, "buffs": buffs,
            "ailment_threshold": thresholds, "poise_threshold": poise,
            "poise": {"ot": {w: {k: ot[w][k] for k in sorted(ot[w])} for w in ("character", "monster")},
                      "rarity_final": {k: rarity[k] for k in sorted(rarity)},
                      "per_player_final": {k: players[k] for k in sorted(players)}},
            "skills": [list(r) for r in skills],
            "stats": {s: {"wording": wording(csd_text, s)} for s in STATS},
            "merge_modes": merge_modes or {}}


def skill_rows(tables, levels, parts):
    """[[effect id, level, part, {stat id: value}]] of the skills whose own stat set holds a build side stat of this model. Values of one
    stat add up; a later part also takes the primary set's stats (as in `catalog.skill_dot`)."""
    ids, pattern = _stat_ids(tables), re.compile("^(" + "|".join(re.escape(x) for x in SKILL_STATS) + ")$")
    primary, out = {}, []

    def add(effect, level, part, found):
        totals = {}
        for stat, value in found:
            totals[stat] = totals.get(stat, 0) + value
        totals = {k: totals[k] for k in sorted(totals) if totals[k]}
        if totals:
            out.append([effect, level, part, totals])
    for lv in levels:
        found = _hits(tables, ids, lv["set_row"], lv["stat_level_row"], pattern)
        primary[lv["effect_id"], lv["level"]] = found
        add(lv["effect_id"], lv["level"], 1, found)
    for p in parts:
        found = _hits(tables, ids, p["set_row"], p["stat_level_row"], pattern)
        if found:
            add(p["effect_id"], p["level"], p["part"], found + primary[p["effect_id"], p["level"]])
    return out


def _capture_skills(install, tools):
    inputs = read_tables(install, tools, typed3=True)
    data = typed_build(inputs, "catalog.typed_damage/3")
    return skill_rows(inputs[-1]["tables"], data["levels"], project_parts(inputs[-1]["tables"], data["levels"]))


def _mod_values(rows, ids, wanted, stat):
    """{rarity: value of `stat`} on the monster modifiers `wanted` {rarity: modifier id}."""
    out = {}
    for x in rows:
        for name, mod in wanted.items():
            if x["Id"] == mod:
                for k in (1, 2, 3, 4):
                    if x[f"Stat{k}"] is not None and ids[x[f"Stat{k}"]] == stat:
                        out[name] = x[f"Stat{k}Value"][0]
    return out


def capture(install, tools):
    build_id, versions, digest, raw = read_files(install, tools, (CSD, MONSTER_OT, CHARACTER_OT), TABLES)
    for path in (CSD, MONSTER_OT, CHARACTER_OT):
        if raw["contents"].get(path) is None:
            raise ValueError(f"{path} not found in the client")
    t = raw["tables"]
    constants = {x["Id"]: (x["Value"], x["Divisor"]) for x in t["GameConstants"] if x["Id"] in CONSTANTS}
    popups = {x["Id"]: x["Definition"] for x in t["KeywordPopups"] if x["Id"] in POPUPS}
    for name in POPUPS:
        if name not in popups:
            raise ValueError(f"KeywordPopups lacks {name}")
    ids = [x["Id"] for x in t["Stats"]]
    buffs = {}
    for x in t["BuffDefinitions"]:
        if x["Id"] in BUFFS:
            buffs[x["Id"]] = {"merge_mode": x["MergeMode"], "buff_limit": x["BuffLimit"], "description": x["Description"],
                              "stats": [ids[i] for i in x["Stats"]], "count_stats": [ids[i] for i in x["Stats2"]],
                              "condition_stats": [ids[i] for i in x["ConditionStats"]]}
    if sorted(buffs) != sorted(BUFFS):
        raise ValueError("BuffDefinitions lacks one of " + ", ".join(BUFFS))
    levels = [(int(x["DisplayLevel"]), x["AilmentThreshold"], x["PoiseThreshold"]) for x in t["DefaultMonsterStats"]]
    if [lv for lv, _, _ in levels] != list(range(1, len(levels) + 1)):
        raise ValueError("DefaultMonsterStats: levels are not 1..n")
    ot = {"monster": parse_ot(raw["contents"][MONSTER_OT], (*OT_DECAY, PLAYERS_STAT)),
          "character": parse_ot(raw["contents"][CHARACTER_OT], OT_DECAY)}
    body = build(constants, popups, buffs, [a for _, a, _ in levels], [p for _, _, p in levels], ids, raw["contents"][CSD],
                 ot=ot, rarity=_mod_values(t["Mods"], ids, RARITIES, RARITY_STAT),
                 players=_mod_values(t["Mods"], ids, RARITY_PLAYERS, PLAYERS_STAT), skills=_capture_skills(install, tools))
    return {**body, "sources": {"steam_build": build_id, "tools": versions, "schema_sha256": digest,
                                "files": raw["files"], "bundles": raw["bundles"]}}


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("rules"), dict)):
        raise ValueError("invalid or stale elemental ailments snapshot")
    return snapshot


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
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["stats"]), len(snap["skills"]), content_hash(snap))


if __name__ == "__main__":
    main()
