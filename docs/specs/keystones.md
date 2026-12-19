# Keystones (#258)

Client rows only (`PassiveSkills.IsKeystone`, the `Default` passive graph, `KeywordPopups.Definition`, the stat descriptions).
Path of Building is a test oracle in `scripts/check_keystones_pob.py` and is not read by the engine. Code: `pob2opt/catalog/keystones.py`.
Evidence: `docs/evidence/P07/keystones-2e216b1/README.md`.

## Flag path

A keystone allocated on the tree, or granted by a worn item or a socketed jewel, arrives as a FLAG row named by its stat id (the stat
lexicon's reading; nothing in the lexicon or `catalog.passives` changes). With a keystones snapshot (`catalog.keystones/1`, pinned by hash:
`from_client(..., hashes["keystones"])` or `DamageReplay(keystones=(snapshot, hash))`) `keystones.read` takes those rows:

* a keystone with engine flags sets them once however many sources grant it, and its rows count as applied;
* a keystone without flags keeps its row unapplied with the missing mechanic as the reason;
* a partly modeled keystone also lists its stat as partial (one unread unit in coverage).

The hit reads `accuracy_doubled`, `never_crit`, `damage_75_to_fire` and `fire_spell_fire_to_chaos` (`combat.modifiers.bucket`, `damage_replay`).
`combat.defences.defences(..., keystone_index=...)` reads `life_is_1`, `chaos_immune`, `evasion_to_armour`, `no_mana`, `no_spirit` and
`strength_life_halved`. Chaos immunity removes chaos damage from the enemy hit in the survival numbers of `client_score`.
Without the snapshot nothing changes and the result key `keystones` is absent.

A hit applies a keystone flag only when the flag changes that hit: accuracy doubled needs an attack, never crit and Avatar of Fire always count, Blackflame
Covenant needs a Fire spell. A keystone row no hit flag changes stays in the hit's `unapplied` list (reason "defences only" or "no effect on this hit"), so
defence-only keystones are visible in a hit-only run. A run with at least one applied keystone flag appends `+9` to its rule: `typed-hit/6+9`, `typed-hit/7+9`
(conditions), `typed-hit/8+9`. The marker composes, so the condition marker is kept. Any other run keeps its rule.

A rule is written against the client definition lines of its keystone. A changed definition, a snapshot of another build than the passives
snapshot, or a keystone on the tree that has no rule is refused as stale.

## Model choices (#135)

Each choice names what the client text says and what it does not settle. The oracle rows are in `docs/evidence/P07/keystones-2e216b1/oracle.txt`.

* Resolute Technique: the client definition is "Accuracy Rating is Doubled" and "Never deal Critical Hits". Doubling is one MORE of 100 on accuracy, applied once
  however many sources grant it (engine choice; the text does not say whether sources stack; rows `*/resolute_technique`, `*+eva/resolute_technique`: accuracy 336 to 672,
  hit chance 53 to 75). A spell has no accuracy, so doubling has no effect there. Never crit sets the crit chance to 0.
  "Hits cannot be evaded" (the issue text) is not in the client definition and is not modeled. The oracle reports `CritMultiplier` 0 for a build that never
  crits; the engine keeps its multiplier and an effective crit of 0, and the comparison reads the crit chance.
* Avatar of Fire: 75% of the damage of every other type converts to fire and the rest of the other types is not dealt. Skill conversion and this conversion
  share one table here, so a skill that converts damage itself is refused: the text does not say how the two share the 100% budget. Rows `*/keystone_avatar_of_fire`.
* Blackflame Covenant: all fire damage of a fire spell converts to chaos. The ignite and flammability lines have no slot (partial). Rows `fireball*/keystone_fire_spells_become_chaos_spells`.
* Chaos Inoculation: life 1 and chaos damage removed from the enemy hit in survival. Engine model choice: immunity is not a resistance, so penetration does not lower
  it; the text only says "Immune to Chaos Damage". The oracle rows `*/keystone_chaos_inoculation` check the pools (Life 1), not survival. Bleed immunity has no slot (partial).
* Iron Reflexes: the text says all Evasion Rating converts to Armour. Engine model choice: the evasion base (items and global) joins the armour base before the armour
  modifiers, so armour increases and more rows scale it, and evasion is 0. The text does not settle that order. Rows `*/keystone_iron_reflexes`
  (`fireball_fire_nodes+body`: Armour 216 to 410, Evasion 194 to 0).
* Blood Magic and Embrace the Night: mana and spirit are 0; the cost conversion and the nightguard lines have no slot (partial). Rows `*/keystone_blood_magic`, `*/keystone_darkness`.
* Giant's Blood: the text says the inherent life of Strength is halved. Engine model choice: half of the client constant `life_per_strength` (2 in this build), so exactly 1 life per
  Strength; the text does not settle the rounding of an odd constant. Rows `*/keystone_giants_blood` (Life 699 to 684). The weapon pairing and attribute requirement lines have no slot (partial).
  Slot rules already name the flag `GiantsBlood` for off-hand rules and still treat it as unknown: wiring the build's flags to them is open.
* Eldritch Battery is refused: doubled mana costs have no slot.

Remaining uncertainty: a partial keystone applies only the quantities listed. The oracle agrees on those quantities in 135 variants and says nothing on the unmodeled
lines. The rule table is hand-written engine code checked against the client text, not derived from it.

## Table

165 keystone nodes in the client. 38 are on the default passive tree: 3 modeled, 5 partial, 30 refused. 2 more carry a character keystone id and are
not on the tree. 125 are atlas, league or map nodes.

| Keystone | Stat | Status | Flags | Missing mechanic |
|---|---|---|---|---|
| Ancestral Bond (45202) | `keystone_ancestral_bond` | refused | - | no totem model |
| Arcane Archery (55208) | `keystone_arcane_archery` | refused | - | weapon pairing and wand bonus rules are not modeled |
| Avatar of Fire (18684) | `keystone_avatar_of_fire` | modeled | damage_75_to_fire | - |
| Blackflame Covenant (42680) | `keystone_fire_spells_become_chaos_spells` | partial | fire_spell_fire_to_chaos | no ignite or flammability model |
| Blood Magic (51749) | `keystone_blood_magic` | partial | no_mana | skill costs are not converted to life costs (no life cost slot) |
| Bulwark (56605) | `keystone_bulwark` | refused | - | no dodge roll model |
| Chaos Inoculation (56349) | `keystone_chaos_inoculation` | partial | life_is_1, chaos_immune | no bleed model (the bleed immunity is not read) |
| Conduit (33979) | `keystone_conduit` | refused | - | no charge or ally model |
| Crimson Assault (9085) | `keystone_crimson_assault` | refused | - | no bleed or aggravate model |
| Eldritch Battery (57513) | `keystone_eldritch_battery` | refused | - | doubled mana costs have no slot |
| Elemental Equilibrium (46742) | `keystone_elemental_equilibrium` | refused | - | no elemental infusion remnant model |
| Embrace the Night (14793) | `keystone_darkness` | partial | no_spirit | no nightguard model |
| Emergency Aid (33255) | `keystone_emergency_aid` | refused | - | no companion or flask model |
| Eternal Youth (33404) | `keystone_eternal_youth` | refused | - | no life recharge or flask model |
| Giant's Blood (32349) | `keystone_giants_blood` | partial | strength_life_halved | attribute requirements of items are not checked; weapon pairing rule: the off-hand flag of slot rules is not wired to the build |
| Glancing Blows (19288) | `keystone_glancing_blows` | refused | - | no deflect model, and incoming rolls evade once (no unlucky roll) |
| Heartstopper (34497) | `keystone_heartstopper` | refused | - | no damage over time taken model |
| Hollow Palm Technique (64601) | `keystone_hollow_palm_technique` | refused | - | no unarmed or quarterstaff replacement attack model |
| Indomitable Will (16498) | `keystone_add_mana_to_thresholds_instead_of_energy_shield` | refused | - | no stun or ailment threshold model |
| Iron Reflexes (28492) | `keystone_iron_reflexes` | modeled | evasion_to_armour | - |
| Lord of the Wilds (61942) | `keystone_lord_of_the_wilds` | refused | - | no sceptre pairing or reservation efficiency model |
| Mind Over Matter (45918) | `keystone_mana_shield` | refused | - | no damage path from mana before life in survival, no mana recovery model |
| Necromantic Talisman (39935) | `minions_get_amulet_stats_instead_of_you` | refused | - | no minion model: the amulet bonuses would move to minions |
| Oasis (25100) | `keystone_oasis` | refused | - | no flask or charm model |
| Pain Attunement (55048) | `keystone_pain_attunement` | refused | - | no low life or recently hit state, incoming crit bonus is not read from the character |
| Primal Hunger (37484) | `keystone_druidic_rage` | refused | - | no rage model |
| Resolute Technique (44017) | `resolute_technique` | modeled | accuracy_doubled, never_crit | - |
| Resonance (25520) | `keystone_charge_cycle` | refused | - | no charge model |
| Ritual Cadence (11230) | `keystone_auto_invocation` | refused | - | no invocation or trigger model |
| Scarred Faith (49547) | `keystone_alternate_es_recovery` | refused | - | no recoup, recharge or energy shield recovery model |
| Trarthan Ingenuity (33420) | `keystone_trarthan_rebellion_technique` | refused | - | no grenade skill or mana flask model |
| Trusted Kinship (41861) | `keystone_2_companions` | refused | - | no companion or reservation efficiency model |
| Unwavering Stance (14540) | `keystone_unwavering_stance` | refused | - | no stun or sprint model |
| Vaal Pact (33369) | `keystone_vaal_pact` | refused | - | no life leech or life recovery model |
| Whispers of Doom (47759) | `keystone_hex_master` | refused | - | no curse model |
| Wildsurge Incantation (49363) | `keystone_wildsurge_incantation` | refused | - | no storm or plant spell rule |
| Withering Disintegration (59451) | `keystone_withering_disintegration` | refused | - | no damage over time or enemy debuff model |
| Zealot's Oath (52) | `keystone_zealots_oath` | refused | - | no life regeneration or energy shield recharge model |

Not on the default tree:

| Node | Stat | Reason |
|---|---|---|
| Dance with Death (14226) | `keystone_dance_with_death` | not on the default passive tree; no parry or heavy stun model |
| [UNUSED] Ghost Reaver (64385) | `convert_all_life_leech_to_energy_shield_leech` | not on the default passive tree; unused node, no leech model |

125 atlas, league and map keystone nodes: not a character passive (atlas, league or map node).
