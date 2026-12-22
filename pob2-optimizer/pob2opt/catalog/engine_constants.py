"""Engine constants. Values the client states are read from `catalog.client_values` (pinned snapshot, #318); the rest are declared.

Read from the client text: life per Strength, mana per Intelligence, accuracy per Dexterity (KeywordPopups `Strength`,
`Dexterity`, `Intelligence`), the maximum maximum resistance 90 (`MaximumResistances`) and the energy shield taken per point of
chaos damage, 2 (`Chaos`). The armour reduction cap 90 is `ClientStrings` `CharacterPanelArmourDesc`.

From the executable (`catalog.client_executable`, #339): ARMOUR_RATIO 10, RESIST_FLOOR -200, the deflect constants 0.12, 1.5 and the
cap 95. The data files below hold none of them.

Still declared (the solver limits, and the block cap below). No client source found; searched (build 27491293):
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

from . import client_executable, client_values, client_values_pinned

CLIENT_VALUES = client_values.load(client_values_pinned.SNAPSHOT, client_values_pinned.DIGEST)["values"]

# Attribute bonuses of the character (catalog.class_base), from the client's Strength, Dexterity and Intelligence texts.
LIFE_PER_STRENGTH = CLIENT_VALUES["life_per_strength"]
MANA_PER_INTELLIGENCE = CLIENT_VALUES["mana_per_intelligence"]
ACCURACY_PER_DEXTERITY = CLIENT_VALUES["accuracy_per_dexterity"]

# Incoming hit model (combat.incoming, combat.defences).
ARMOUR_RATIO = client_executable.value("armour_ratio")  # physical hit reduced by armour / (armour + ARMOUR_RATIO * hit) (executable)
MAX_RESIST_CAP = CLIENT_VALUES["max_resistance_cap_pct"]  # highest maximum resistance a character can reach (client text)
RESIST_FLOOR = client_executable.value("resistance_floor")  # lowest resistance (executable)
CHAOS_ES_MULTIPLIER = CLIENT_VALUES["chaos_es_multiplier"]  # points of energy shield taken per point of chaos damage (client text)

# Hits-to-die solver limits (combat.incoming): the search runs in batches of HITS_SPEEDUP and stops at the damage or
# iteration limit. They bound the search; they are not game values.
HITS_SPEEDUP = 8
HITS_MAX_DAMAGE = 100000000
HITS_MAX_ITERATIONS = 50

# Block and deflection (combat.incoming, combat.defence_taken, #316). The client gives: the base maximum block, 50 (Character.ot
# `object_inherent_base_maximum_block_%_from_ot`); the base percent of damage a deflected hit prevents, 40 (GameConstants
# `BasePercentDamageDeflected`, KeywordPopups Deflect); where block and deflection apply (ClientStrings CharacterPanelBlockDesc and
# CharacterPanelDeflectDesc, KeywordPopups Block); the recoup time, 8 seconds (KeywordPopups Recoup).
# From the executable: the deflect chance formula and its cap (instruction at RVA 0x2b94f10). BLOCK_CHANCE_CAP has no client source: it is an
# engine model choice that comes from the reference results the engine is checked against (docs/evidence/defence-taken-316), and the
# executable has no such clamp. Searched, build 27491293:
#   * every DAT table whose name holds Block, Deflect, Evasion, Evade, Accuracy, Hit, Cap, Limit, Maximum or Constant (GameConstants,
#     DefaultMonsterStats, ArmourTypes, ShieldTypes, DamageCalculationTypes, CharacterPanelStats, CharacterPanelDescriptionModes, KeywordPopups,
#     ClientStrings, ClientStrings2, KeywordPopupModReference and the stat set tables);
#   * the stats `chance_to_deflect_%_estimate`, `effective_chance_to_deflect_%_estimate`, `chance_to_evade_%_estimate`,
#     `virtual_maximum_block_%`, `intermediary_maximum_block_%`, `combined_additional_maximum_block_%` and `maximum_chance_to_evade_%`:
#     they are Stats rows with no description and no value in any file read; the game computes them at run time;
#   * Character.ot (extends nothing: no parent file) and every stat description file (845, Data/StatDescriptions/**/*.csd), including the
#     text of `additional_maximum_block_%` ("+N% to maximum Block chance"), which gives no cap;
#   * all KeywordPopups and ClientStrings text: they give the 40 percent and the scope above, no chance formula and no cap.
BLOCK_CHANCE_CAP = 90  # highest maximum block chance of the reference results; the client has no such clamp (used only with reference_block_cap)
DEFLECT_CHANCE_CAP = round(client_executable.value("deflect_cap") * 100)  # highest deflect chance (executable)
# deflect chance = trunc(100 * min(1.5 * (1 - accuracy / (accuracy + rating * DEFLECT_RATING_SCALE)), 0.95)), in float32: the executable
# at 0x2b94f10 and 0x2757130 (`combat.client_rules.deflect`). DEFLECT_ACCURACY_OFFSET belongs to the reference's form of it.
DEFLECT_RATING_SCALE = client_executable.value("deflect_rating_scale")
DEFLECT_ACCURACY_SCALE = round(client_executable.value("deflect_scale") * 100)
DEFLECT_ACCURACY_OFFSET = DEFLECT_ACCURACY_SCALE - 100
# Batch size of the hits-to-die search when recoup or a gain on block is tracked (a solver bound, like HITS_SPEEDUP).
HITS_SPEEDUP_TRACKED = 4
