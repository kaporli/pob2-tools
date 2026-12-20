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
