"""Engine constants. Values the client states are read from `catalog.client_values` (pinned snapshot, #318); the rest are declared.

Read from the client text: life per Strength, mana per Intelligence, accuracy per Dexterity (KeywordPopups `Strength`,
`Dexterity`, `Intelligence`), the maximum maximum resistance 90 (`MaximumResistances`) and the energy shield taken per point of
chaos damage, 2 (`Chaos`). The armour reduction cap 90 is `ClientStrings` `CharacterPanelArmourDesc`.

Still declared (ARMOUR_RATIO, RESIST_FLOOR and the solver limits). No client source found; searched (build 27491293):
  * `Character.ot` and `Monster.ot` stat blocks, every stat by name: no resistance floor and no armour ratio.
  * `GameConstants`, every row by id: monster, ailment, stun, charge and price constants only.
  * `Stats` ids (30151): nothing for a resistance floor or an armour ratio.
  * `stat_descriptions.csd` and the other description files, `KeywordPopups` (all 1174 rows) and `ClientStrings` (both tables): the
    `Armour` popup says reduction is "proportional to the amount of Hit damage" and more effective on smaller hits, with no
    ratio; no text gives a lowest resistance.
  * Schema tables (1687) by name and column: `CharacterPanelStats` has display text and stat references, no number;
    `MonsterResistances`, `MonsterArmours`, `ResistancePenaltyPerAreaLevel`, `HideoutResistPenalties` are monster or area data.

So these values are engine model choices. They are kept because the whole-build score and the defence audits are checked against
reference results that use them; a client source would replace them here and nowhere else. See docs/specs/client-values.md.
"""
from __future__ import annotations

from . import client_values, client_values_pinned

CLIENT_VALUES = client_values.load(client_values_pinned.SNAPSHOT, client_values_pinned.DIGEST)["values"]

# Attribute bonuses of the character (catalog.class_base), from the client's Strength, Dexterity and Intelligence texts.
LIFE_PER_STRENGTH = CLIENT_VALUES["life_per_strength"]
MANA_PER_INTELLIGENCE = CLIENT_VALUES["mana_per_intelligence"]
ACCURACY_PER_DEXTERITY = CLIENT_VALUES["accuracy_per_dexterity"]

# Incoming hit model (combat.incoming, combat.defences).
ARMOUR_RATIO = 10  # physical hit reduced by armour / (armour + ARMOUR_RATIO * hit)
MAX_RESIST_CAP = CLIENT_VALUES["max_resistance_cap_pct"]  # highest maximum resistance a character can reach (client text)
RESIST_FLOOR = -200  # lowest resistance
CHAOS_ES_MULTIPLIER = CLIENT_VALUES["chaos_es_multiplier"]  # points of energy shield taken per point of chaos damage (client text)

# Hits-to-die solver limits (combat.incoming): the search runs in batches of HITS_SPEEDUP and stops at the damage or
# iteration limit. They bound the search; they are not game values.
HITS_SPEEDUP = 8
HITS_MAX_DAMAGE = 100000000
HITS_MAX_ITERATIONS = 50
