"""Buff skills that stand between an enemy hit and the Life (#351): Guard, the Sorcery Ward barrier, Barkskin, Self Sacrifice. See
docs/specs/granted-buffs.md.

Client rules:
* Guard (keyword text): one buff at a time, the larger stays, at most 200 percent of maximum Life, hits only. `combat.sustain` holds that rule; the
  functions here give the amounts.
* Encase in Jade: round half away(maximum Life x percent / 100) of Guard per Jade consumed (0x27c9680); no Jade is gained while it holds (text).
* Stone Ward: stores a percent of the Physical damage prevented from hits, up to a cap, and nothing while its Guard holds (text, stat of the used skill).
* Cloak of Darkness: Guard per Darkness consumed, for its own duration.
* Sorcery Ward: a barrier of percent x Armour + percent x Evasion, each rounded half away, times (100 + strength) / 100, rounded, at most the
  skill's cap and 32000 (0x27dcc50). It takes the Elemental damage of hits before Mana, Energy Shield and Life, with
  `AEGIS_EVERY` the Physical and Chaos damage too (text of the notable). It is whole again `aegis_recharge_delay_ms`
  after it stops taking damage or is depleted (text).
* Barkskin: a percent of the Energy Shield an enemy hit removes, as base Armour for its duration, a stack per hit (`player_line.Stacks`); at most the Armour of the worn
  armour items (0x27284d0), and the increases of Armour apply to it (0x2728590).

Model choices: 1. The player uses Encase in Jade, Stone Ward and Self Sacrifice when, and as often as, that serves best, or not at all
(`evaluation.held_buffs_score`). 2. Jade is gained and Stone Ward stores again once no Guard is left. 3. Self Sacrifice is not used again while the
last one recovers. 4. The Sorcery Ward barrier comes before Guard: the client states no order.
"""
from __future__ import annotations

from fractions import Fraction

from .curses import half_away

AEGIS_MOST = 32000
ELEMENTS, EVERY = ("lightning", "cold", "fire"), ("chaos", "lightning", "cold", "fire", "physical")  # in the order the pools take a hit
AEGIS_EVERY = "sorcery_ward_applies_to_physical_chaos"
JADE_EVERY, JADE_MAX = "buildup_jade_every_x_ms", "max_jade_stacks"
STONE_DURATION = "stone_ward_guard_duration_ms"
AEGIS_STRENGTH, AEGIS_FLAT = "aegis_+%_strength", "aegis_unique_shield_max_value"
SKILL_READ = {
    "EncaseInJadePlayer": ("maximum_life_%_damage_absorbed_per_jade_consumed", "base_skill_effect_duration"),
    "StoneWardPlayer": ("stone_ward_gains_%_of_mitigated_physical_damage_as_guard", "stone_ward_maximum_stored_mitigated_physical_damage"),
    "CloakOfDarknessPlayer": ("skill_buff_grants_gain_X_guard_per_darkness_consumed", "skill_buff_grants_guard_on_darkness_consumed_duration_ms"),
    "BarkskinPlayer": ("barkskin_armour_to_gain_as_%_of_energy_shield_lost_to_enemy_hits", "base_skill_effect_duration"),
    "SelfSacrificePlayer": ("self_sacrifice_%_of_maximum_life_to_sacrifice", "self_sacrifice_recover_%_of_sacrificed_life_as_energy_shield",
                            "self_sacrifice_energy_shield_recovery_duration_ms"),
}
AEGIS = "SorceryWardPlayer"
AEGIS_READ = ("aegis_unique_shield_max_value_from_%_armour_evasion", "aegis_unique_shield_max_value_unscalable_cap", "aegis_recharge_delay_ms")


def aegis_value(percent, armour, evasion, cap, strength=0, flat=0):
    """What the barrier takes before it is depleted (0x27dcc50)."""
    whole = half_away(Fraction(percent) * int(armour) / 100) + half_away(Fraction(percent) * int(evasion) / 100) + flat
    return max(min(half_away(Fraction(max(100 + strength, 0)) * whole / 100), int(cap), AEGIS_MOST), 0)


def jade_guard(life, percent, jade):
    """Guard of `jade` consumed stacks."""
    return jade * half_away(Fraction(percent) * int(life) / 100)


def mean_jade(most, every_s, duration_s):
    """The mean Jade held when every use consumes `most` stacks, one stack comes every `every_s` and none while the Guard holds, for all of its
    duration."""
    return every_s * Fraction(most * (most - 1), 2) / (duration_s + most * every_s)


def stored(prevented_per_s, percent, cap, seconds):
    """What a store holds after `seconds` of hits."""
    return min(Fraction(prevented_per_s) * percent / 100 * seconds, Fraction(cap))


AEGIS_READER = "Sorcery Ward barrier (combat.guard_buffs) in the survival timeline, standard mode"
AEGIS_ORDER = "the client states no order of the barrier and Guard; it is taken before Guard"
READER = "guard buffs (combat.guard_buffs, standard mode, score_held_buffs)"
DECLARED = {"CloakOfDarknessPlayer": "the Darkness consumed per second is declared (Scenario.events)"}
PLAY = "the uses are chosen from a grid: a better play can exist, and where the Mana falls short score_mana pays for these uses or for none"
PARTIAL = {"EncaseInJadePlayer": PLAY, "StoneWardPlayer": PLAY, "SelfSacrificePlayer": "it is not used again while the Energy Shield of the last use comes back; the client does not say what a second use does to it"}


def skill_claims():
    """{effect id: {stat id: (status, reader, reason)}} of the skills' own stats."""
    out = {e: {s: (("modeled_declared", f"{READER}; {DECLARED[e]}", "") if e in DECLARED else ("partial", READER, PARTIAL[e]) if e in PARTIAL
                   else ("modeled", READER, "")) for s in stats}
           for e, stats in SKILL_READ.items()}
    out["StoneWardActivePlayer"] = {STONE_DURATION: ("partial", READER, PLAY)}
    return {**out, AEGIS: {s: ("partial", AEGIS_READER, AEGIS_ORDER) for s in AEGIS_READ}}
