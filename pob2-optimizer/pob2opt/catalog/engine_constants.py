"""Declared engine constants: values the engine uses that no game client file gives.

No client source found; searched (build 27491293):
  * `Character.ot` and `Monster.ot` stat blocks, every stat by name: 100 player stats and 33 monster stats. They hold the base
    maximum resistance (75), the physical reduction caps and the per-level rates (catalog.client_constants), but no
    per-attribute rate, no resistance cap above 75, no resistance floor and no armour ratio.
  * `GameConstants`, every row by id: monster, ailment, stun, charge and price constants only.
  * `Stats` ids (30151): nothing for an inherent attribute bonus, a resistance floor or an armour ratio. Only
    `maximum_*_damage_resistance_%` (the base 75 and modifiers), `override_maximum_damage_resistance_%`, the
    `*_inherently_grants_*_instead` swap stats and `gain_no_inherent_bonus_from_*`. The swap stats give the swapped rates
    (5 accuracy per Strength, 2 mana per Dexterity, 2 life per Intelligence), not the base ones.
  * `stat_descriptions.csd` and the other description files: no text for the base attribute bonuses, a resistance cap or
    an armour ratio. The only attribute text is the modifier `+1 to Armour per Strength`.
  * Schema tables (1687) by name and column: `CharacterPanelStats` has display text and stat references, no number;
    `MonsterResistances`, `MonsterArmours`, `ResistancePenaltyPerAreaLevel`, `HideoutResistPenalties` are monster or area data.

So each value below is an engine model choice. It is kept because the whole-build score and the defence audits are
checked against reference results that use it; a client source would replace it here and nowhere else.
"""
from __future__ import annotations

# Attribute bonuses of the character (catalog.class_base).
LIFE_PER_STRENGTH = 2
MANA_PER_INTELLIGENCE = 2
ACCURACY_PER_DEXTERITY = 6

# Incoming hit model (combat.incoming, combat.defences).
ARMOUR_RATIO = 10  # physical hit reduced by armour / (armour + ARMOUR_RATIO * hit)
MAX_RESIST_CAP = 90  # highest maximum resistance a character can reach
RESIST_FLOOR = -200  # lowest resistance
CHAOS_ES_MULTIPLIER = 2  # chaos damage takes this many points of energy shield per point

# Hits-to-die solver limits (combat.incoming): the search runs in batches of HITS_SPEEDUP and stops at the damage or
# iteration limit. They bound the search; they are not game values.
HITS_SPEEDUP = 8
HITS_MAX_DAMAGE = 100000000
HITS_MAX_ITERATIONS = 50

# Block and deflection (combat.incoming, combat.defence_taken, #316). The client gives: the base maximum block, 50 (Character.ot
# `object_inherent_base_maximum_block_%_from_ot`); the base percent of damage a deflected hit prevents, 40 (GameConstants
# `BasePercentDamageDeflected`, KeywordPopups Deflect); where block and deflection apply (ClientStrings CharacterPanelBlockDesc and
# CharacterPanelDeflectDesc, KeywordPopups Block); the recoup time, 8 seconds (KeywordPopups Recoup).
# No client source found for the values below; they are engine model choices that come from the reference results the engine is checked against
# (docs/evidence/defence-taken-316). Searched, build 27491293:
#   * every DAT table whose name holds Block, Deflect, Evasion, Evade, Accuracy, Hit, Cap, Limit, Maximum or Constant (GameConstants,
#     DefaultMonsterStats, ArmourTypes, ShieldTypes, DamageCalculationTypes, CharacterPanelStats, CharacterPanelDescriptionModes, KeywordPopups,
#     ClientStrings, ClientStrings2, KeywordPopupModReference and the stat set tables);
#   * the stats `chance_to_deflect_%_estimate`, `effective_chance_to_deflect_%_estimate`, `chance_to_evade_%_estimate`,
#     `virtual_maximum_block_%`, `intermediary_maximum_block_%`, `combined_additional_maximum_block_%` and `maximum_chance_to_evade_%`:
#     they are Stats rows with no description and no value in any file read; the game computes them at run time;
#   * Character.ot (extends nothing: no parent file) and every stat description file (845, Data/StatDescriptions/**/*.csd), including the
#     text of `additional_maximum_block_%` ("+N% to maximum Block chance"), which gives no cap;
#   * all KeywordPopups and ClientStrings text: they give the 40 percent and the scope above, no chance formula and no cap.
BLOCK_CHANCE_CAP = 90  # highest maximum block chance
DEFLECT_CHANCE_CAP = 95  # highest deflect chance
# deflect chance = 100 - round(accuracy / (accuracy + rating * DEFLECT_RATING_SCALE) * DEFLECT_ACCURACY_SCALE - DEFLECT_ACCURACY_OFFSET)
DEFLECT_RATING_SCALE = 0.12
DEFLECT_ACCURACY_SCALE = 150
DEFLECT_ACCURACY_OFFSET = 50
# Batch size of the hits-to-die search when recoup or a gain on block is tracked (a solver bound, like HITS_SPEEDUP).
HITS_SPEEDUP_TRACKED = 4
