# Conditions and enemy states from the build (#343, opt-in)

The largest unmodeled coverage family is the conditional stat ("while X", "if you've Y recently", "against Z enemies"). With the opt-in
`ClientScorer.score_uptime(build, enemy, scenario)` (spec `condition-uptime.md`) each condition wording now gets an uptime or a count from
the build and the scenario, and the score is the time average over the condition states. Defaults, `Score` and pinned digests are
unchanged. Parent #80, #23. Code: `combat/conditions.py` (classify, derive), `catalog/condition_keywords.py` (client snapshot),
`combat/uptime.py` (`classify`, `evaluate_condition`, `weighted`), `evaluation/client_score.py` (`_condition_facts`, `_enemy_states`).

## Classification of the wordings in the client

Every `requires` wording of a scored row of a mod or passive node (323 distinct wordings, 1534 occurrences, read with the stat's own text; 1310
more occurrences of "for Supported Skills" were a collector artefact, see Coverage) falls in one of three groups.

| Group | Wordings | Occurrences | What it is |
|---|---|---|---|
| derived | 109 | 507 | a state or count with a derivation below |
| scope | 85 | 703 | names another entity or a skill kind, not a state: "for Minions" (495), "for Allies in your Presence", "for Companions", "for Totems", "for Herald Skills", "on Equipped Helmet", "for Hits against you". Filed under that entity's family in the coverage map (`coverage_map.scope_family`), still `conditional` |
| open | 129 | 324 | no derivation yet, listed under Not derived |

## Derivations (each consumed by `score_uptime`)

| Family | Wordings | Derivation | Client data |
|---|---|---|---|
| skill | "with Lightning Skills", "for Channelling Skills", "with Warcries", "for Projectile Attack Skills", "with Elemental Skills", "while Shapeshifted" | 1 when the skill's own types have the type (Elemental: Fire, Cold or Lightning; Shapeshifted: a Shapeshift skill is the main skill), else 0 | ActiveSkillType ids (each name in the vocabulary must exist in the table, checked at capture) |
| gear | "while Dual Wielding", "while holding a Shield", "while wielding a Quarterstaff", "... a Martial Weapon", "with Maces or Sceptres", "with Unarmed Attacks", "while your Off Hand is empty" | 0 or 1 from the worn bases (class of the weapon, class of the off hand) | KeywordPopups DualWield ("two Martial Weapons, one in each hand"), Unarmed ("no equipped Martial or Caster Weapon"), MartialWeapon, CasterWeapon |
| pool | "per 10 Dexterity", "per 100 of your maximum Life", "per 450 Evasion Rating", "per Level", "per Equipped Item" | a count: floor(total / N) of the unconditioned build, the same in every state | defence totals of the model |
| life | "while on Low Life" (3 wordings), "while on Low Mana", "while you have Energy Shield"; "when on Full Life" joins the existing Full Life | Low Life: 1 when a worn stat makes you count as on Low Life, else the share of the survival window at or below the threshold (below). Low Mana: from the mana report. ES: the pool | KeywordPopups LowLife and LowMana: 35 percent (parsed) |
| enemy state | "against Bleeding / Ignited / Burning / Shocked / Frozen / Blinded / Dazed / Taunted Enemies", "against Enemies affected by Elemental Ailments / Ailments" | 1 - (1 - p)^n, p the chance per hit, n the hits in the state's duration (the trial rule of "recently") | ignite, bleed, poison: `combat.ailments` rules (chance, duration). Shock, freeze, blind, daze, stun, taunt: the build's chance stats (`catalog.condition_keywords.CHANCE_STATS`, ids checked in the client) and the default duration of KeywordPopups Shock 8, Freeze 4, Blind 4, Daze 8, Taunt 3 (non-player) |
| recent | "dealt a Melee Hit", "Projectile Attack Hit", "Non-Critical Hit", "Cast a Spell", "Attacked", "used a Movement / Fire / Cold Skill", "Ignited / Shocked / Frozen an Enemy", "killed a Bleeding Enemy", "Shapeshifted to an Animal form" | the use or hit stream when the skill's types allow it, else no source; state inflictions from the state's chance per hit; kills of a Bleeding or Taunted enemy are the kill stream times the state's uptime | window: 4 s (client) or the N of "in the past N seconds" |
| none | "while you have no Endurance Charges" | the charge distribution at 0 | `charge_sources` |
| kills | "if you've Killed Recently" | `Scenario.derive_kills`: kills per second = dps / the life of a monster of `Build.enemy_level` | DefaultMonsterStats life |

Low Life window model (model choice 22): with no recovery between enemy hits, life falls at the pace the build dies (time to death `T`).
The state starts when the damage taken reaches (energy shield + 65 percent of life) of the pool, at `(that share) x T`, and lasts until the
window ends or death: `u = max(0, min(window, T) - t_low) / window`. This is an upper bound (recovery would lower it) and the mirror of
the Full Life floor. Low Mana: no mana change when the cost is sustained (or paid in life); else mana falls from full at the net cost rate
and `u = max(0, window - 0.65 x seconds_to_empty) / window` (needs `ClientScorer(mana=True)`).

## Scenario inputs (declared, reported with a label)

Only genuine scenario choices stay declared, each reported with its basis "declared" and a label:

| Input | Wordings |
|---|---|
| `Scenario.moving_share` (the route; none given: never moving) | "while moving", "while stationary" |
| `Scenario.enemy_distances` (metres of each enemy: the layout) | "while Surrounded" (client: at least 5 enemies within 3 metres), "while there are no Enemies within 3m", "per Enemy within 2 metres" |
| `Build.distance` (metres to the target) | "against Enemies within 2m", "on targets within 2 metres", "against Enemies further than 6m", "against targets in your Presence" (client: 4 metres) |
| `Build.rarity`, `Scenario.enemy_types` | "against Unique / Rare / Rare or Unique Enemies", "against Undead enemies", "against Demons" |
| `Scenario.events` (events per second) | "dodge rolled", "triggered a skill", "consumed a corpse", "summoned a totem", "consumed an Elemental Infusion", "used a skill from Ready Stance", "been Heavy Stunned" |
| `Scenario.stats`, `kill_rate`, `declared` | as before (`condition-uptime.md`) |

A wording whose input is missing has uptime 0 and basis "no source" with the input to give in the note.

## Model choices (for #135, continuing `condition-uptime.md`)

22. Low Life and Low Mana: upper bounds from damage with no recovery over the survival window (above).
23. An enemy state is a stream of independent hit trials over the state's duration. Shock, freeze, blind, daze, stun and taunt use the chances of the
    build's stats only: the inherent chance from the damage dealt (shock from lightning damage, freeze buildup, chill from cold damage) is not
    modelled, so those uptimes are floors. Chill, maim, hinder, pin, stun duration and immobilise have no chance source and no derivation.
24. "Burning Enemies" is the ignite state (client: Burning "usually occurs because the enemy is Ignited"). "Affected by Elemental Ailments" is the union of ignite, shock and freeze.
25. Counted pool conditions use one pass: the total of the build without the counted rows (the rows would feed the pool they count).
26. Several states of one cause (Ignited, Burning, Elemental Ailments) are independent conditions in the mixture; their joint probability is not.
27. The kill rate is the unconditioned dps over the life of one monster, one after another (no pack, no overkill, monster type and rarity multipliers not applied).
28. A condition on a skill type or on the worn items is 0 or 1; "while Shapeshifted" holds when the main skill is a Shapeshift skill.
29. Facts for the derivations come from the unconditioned score; a counted wording is discovered through `modifiers.record_requires` (a context
    manager that records what `bucket` sees; no result changes).

## Not derived (open wordings, 129 of 323)

Left as `conditional` in the coverage map, each needs a model the engine does not have: self ailments ("while Ignited", "while Bleeding", "while Frozen"),
Immobilised, Pinned, Stunned, Heavy Stunned, Maimed, Hindered and Chilled enemies (no chance source), "while Leeching", Full Mana and Full Energy
Shield, "while Sprinting", Ambushing, Command, Empowered, Opening Blows, Ancestrally Boosted, rage, combo, infusion and devotion counts, Buried Blades, Presence
of allies, "with Fully Broken Armour" (an enemy-states input of `Build`), Armour and Evasion per item, Support Gems socketed, "per allocated Keystone",
"per Curse", truncated wordings of the stat text parser ("against Enemies that are", "while not", "on Enemy").

## Limits of the opt-in

* Only conditions with a fractional uptime (above 0, below 1) are free flips of the mixture (2^n states, at most 512); 0, 1 and counts are fixed. A condition is
  asked for only by a row that would apply with it met (right kind, class, unit and skill scope: `modifiers.record_requires`), so an attack-only row on a spell adds none.
  More than nine fractional conditions are refused with the reason: declare some (`Scenario.declared`).
* The charge-consuming path (`Build.charges`, `_consuming_uptime`) gets no derived conditions: its other conditions keep their declared values, as before.

## Oracle

PoB 0.26.0 (`runs/p12-dev`, `Pob2Engine`, never the MCP server) sets condition flags for what the character wears. `scripts/check_condition_derivations_pob.py` wears
10 variants of two weapon slots in PoB and in the engine (the engine's class of each base comes from the client by base name) and compares six wordings:
61 of 65 rows agree (`docs/evidence/P10-CONDITIONS/gear-rows.json`, `pob-gear-flags.json`), the 5 added rows being "per 10 Strength" at Strength 7, 14, 17, 26 and 27: PoB floors, as the engine does (model choice 25). The four differences are expected and stated: PoB treats a character
holding only a Wand, Staff or Sceptre as Unarmed, the client text says Unarmed means no Martial or Caster Weapon (CasterWeapon: Sceptres, Staves and Wands); PoB
does not count a Sceptre for "Maces or Sceptres", the wording does. The engine follows the client. PoB models no uptime, so the uptimes, counts, Low Life
and the states have no counterpart: `tests/unit/test_condition_derivations.py` states their expected values.

Real client (`scripts/check_condition_derivations.py`, `docs/evidence/P10-CONDITIONS/real-client.json`): a Witch with 12 nodes that carry these wordings, Fireball level 20, enemy level 82: the
conditions with their uptimes, the community score (every condition off) and the weighted score.

## Coverage

`coverage_map.evaluated_condition` follows `uptime.classify`, so a wording counts as modeled only where `score_uptime` derives it (a test checks that
every wording that classifies also evaluates, with and without facts). Overall 19.14% to 25.26% (modeled 5524 to 7293, conditional 2387 to 665);
conditions alone 20.63% (modeled 5955, conditional 1956). The remainder is a collector fix, not a derivation: the collection read mods and nodes with the gem file's wording
("for Supported Skills" on 1310 occurrences, a condition the engine never sees); it now keeps the stat's own text for them (`docs/evidence/COVERAGE-MAP/README.md`).

## Tests

`tests/unit/test_condition_derivations.py` (snapshot parse and refusals, classification table, every classified wording evaluates, each family on facts with stated values,
end to end through `score_uptime` for gear, movement, Low Life, an enemy state, a counted pool, derived kills, recording of `requires`), `test_coverage_map.py`
(scope families), `test_condition_uptime.py` (unchanged), Python 3.10 and 3.12.
