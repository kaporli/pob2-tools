# Conditions and enemy states from the build (#343, opt-in)

The largest unmodeled coverage family is the conditional stat ("while X", "if you've Y recently", "against Z enemies"). With the opt-in
`ClientScorer.score_uptime(build, enemy, scenario)` (spec `condition-uptime.md`) each condition wording now gets an uptime or a count from
the build and the scenario, and the score is the time average over the condition states. Defaults, `Score` and pinned digests are
unchanged. Parent #80, #23. Code: `combat/conditions.py` (classify, derive), `combat/condition_states.py` (#357: more families),
`catalog/condition_keywords.py` (client snapshot, schema /2),
`combat/uptime.py` (`classify`, `evaluate_condition`, `weighted`), `evaluation/client_score.py` (`_condition_facts`, `_enemy_states`).

## Classification of the wordings in the client

Every `requires` wording of a scored row of a mod or passive node (323 distinct wordings, 1534 occurrences, read with the stat's own text; 1310
more occurrences of "for Supported Skills" were a collector artefact, see Coverage) falls in one of three groups.

The counts in this table are #350's. The counts after #357 are under Not derived.

| Group | Wordings | Occurrences | What it is |
|---|---|---|---|
| derived | 118 | 548 | a state or count with a derivation below |
| scope | 85 | 703 | names another entity or a skill kind, not a state: "for Minions" (495), "for Allies in your Presence", "for Companions", "for Totems", "for Herald Skills", "on Equipped Helmet", "for Hits against you". Filed under that entity's family in the coverage map (`coverage_map.scope_family`), still `conditional` |
| open | 120 | 283 | no derivation yet, listed under Not derived |

## Derivations (each consumed by `score_uptime`)

| Family | Wordings | Derivation | Client data |
|---|---|---|---|
| skill | "with Lightning Skills", "for Channelling Skills", "with Warcries", "for Projectile Attack Skills", "with Elemental Skills", "while Shapeshifted" | 1 when the skill's own types have the type (Elemental: Fire, Cold or Lightning; Shapeshifted: a Shapeshift skill is the main skill), else 0 | ActiveSkillType ids (each name in the vocabulary must exist in the table, checked at capture) |
| gear | "while Dual Wielding", "while holding a Shield", "while wielding a Quarterstaff", "... a Martial Weapon", "with Maces or Sceptres", "with Unarmed Attacks", "while your Off Hand is empty" | 0 or 1 from the worn bases (class of the weapon, class of the off hand) | KeywordPopups MartialWeapon and CasterWeapon (the weapon lists, parsed and mapped to ItemClasses ids, each checked to exist), DualWield ("two Martial Weapons, one in each hand", the count parsed), Unarmed ("no equipped Martial or Caster Weapon", the text checked) |
| pool | "per 10 Dexterity", "per 100 of your maximum Life", "per 450 Evasion Rating", "per Level", "per Equipped Item" | a count: floor(total / N) of the unconditioned build, the same in every state | defence totals of the model |
| life | "while on Low Life" (3 wordings), "while on Low Mana", "while you have Energy Shield"; "when on Full Life" joins the existing Full Life | Low Life: 1 when a worn stat makes you count as on Low Life, else the share of the survival window at or below the threshold (below). Low Mana: from the mana report. ES: the pool | KeywordPopups LowLife and LowMana: 35 percent (parsed) |
| enemy state | "against Bleeding / Ignited / Burning / Shocked / Chilled / Frozen / Blinded / Dazed / Taunted / Maimed / Hindered / Stunned / Heavy Stunned / Pinned / Immobilised Enemies", "against Enemies affected by Elemental Ailments / Ailments" | by source. Ignite, bleed, poison: `combat.ailments` (chance per hit, duration). Shock (inherent chance: 1 percent per 4 percent of the Ailment Threshold dealt), chill (cold hits chill without a chance; a chill under the 30 percent minimum is ignored; 8 s), freeze and electrocute (buildup cycle): the elemental model (`combat.elemental`, needs the elemental snapshot and `Build.enemy_level`). Heavy Stunned (a Stunned enemy is taken as Heavy Stunned, as the stun model does), Dazed and Pinned: the stun model (`combat.stun`, needs the stun snapshot, `Build.enemy_level`, and for Pin `Scenario.pins`). Blind, taunt, maim, hinder: the build's chance stats and the default duration. A state with a chance per hit is 1 - (1 - p)^n over the hits in its duration; one that the model gives as a time share (freeze, electrocute, stun, daze, pin) is that share. Immobilised is the union of Frozen, Electrocuted, Pinned and Heavy Stunned | KeywordPopups Shock, Chill (8 s, 30 percent minimum, 50 percent maximum, cold hits chill), Hinder 4 s, Maim 4 s, Pinned 3 s, Blind 4 s, Daze 8 s, Taunt 3 s, Immobilised (parsed into `condition_keywords`); constants and rules of the elemental and stun snapshots |
| recent | "dealt a Melee Hit", "Projectile Attack Hit", "Non-Critical Hit", "Cast a Spell", "Attacked", "used a Movement / Fire / Cold Skill", "Ignited / Shocked / Frozen an Enemy", "killed a Bleeding Enemy", "Shapeshifted to an Animal form" | the use or hit stream when the skill's types allow it, else no source; state inflictions from the state's chance per hit; kills of a Bleeding or Taunted enemy are the kill stream times the state's uptime | window: 4 s (client) or the N of "in the past N seconds" |
| none | "while you have no Endurance Charges" | the charge distribution at 0 | `charge_sources` |
| kills | "if you've Killed Recently" | `Scenario.derive_kills`: kills per second = dps / the life of a monster of `Build.enemy_level` | DefaultMonsterStats life |
| enemy life (#357) | "against Enemies that are on Full Life", "... on Low Life", "against Enemies on Low Life", "for Opening Blows" | the share of the hits of one kill that land in the state (model choice 30) | DefaultMonsterStats life; KeywordPopups OpeningBlow (65, 80, 90, 95 percent by rarity), LowLife (35 percent) |
| self ailment (#357) | "while Ignited / Shocked / Chilled / Frozen", "while Chilled or Frozen" | the enemy's hit on the player (typed damage after the player's mitigation) against the player's Ailment Threshold; trial rule over the player's duration (model choice 31) | KeywordPopups AilmentThreshold (half the Life), Flammability (1 percent per 5), Shock (1 per 4), Ignite 5 s, Shock 4 s, Chill 2 s, Freeze 2 s on players; the elemental model for chill and freeze |
| resource (#357) | "while on Full Energy Shield", "while on Full Mana", "while not on Low Mana", "if Energy Shield Recharge has started in the past 2 seconds" | floors from the enemy hit gaps and the mana report (model choice 32); not Low Mana is the complement of Low Mana | KeywordPopups ESRecharge (4 s base delay), LowMana |
| leech (#357) | "while Leeching", "while Leeching Life" | a hit stream inside one leech instance when the build has a leech stat (model choice 33) | KeywordPopups Leech (over one second) |
| pool, more (#357) | "per 10 Devotion", "per 5 of your lowest Attribute", "per 5% Cold Resistance you have", "per 1% Cold Resistance above 75%", "per 200 of the lowest of Armour and Evasion Rating", "per 8 Armour on Equipped Helmet" and the Evasion, Energy Shield and Armour-and-Evasion forms on Helmet, Gloves, Boots, Shield | floor(total / N): the stat `base_devotion` summed over the build, the attribute and resistance totals of the defence model (resistance capped), the client base defences of the worn piece (model choice 34) | Stats, ArmourTypes |
| recent count (#357) | "per Enemy killed Recently", "for each 200 total Mana you have Spent Recently", "per Critical Hit you've dealt with Spells Recently", "for each type of Elemental Ailment on Enemy" | whole events expected in the window from the kill, crit and mana streams and the enemy states; whole events (model choice 34) | window 4 s ("Recently") or the wording's 8 s |
| count (#357) | "per Power of target" | the monster power of `Build.rarity` | KeywordPopups Power (1, 2, 5, 20) |
| skill cost (#357) | "with Spells that cost Life" | 1 when the main skill is a Spell and the mana report pays in Life | `mana_model` cost resource |
| recent, more (#357) | "if you've Hit an Enemy with a Melee Attack Recently" | the melee hit stream | as "dealt a Melee Hit" |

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
| `Scenario.events` (events per second) | "dodge rolled", "triggered a skill", "consumed a corpse", "summoned a totem", "consumed an Elemental Infusion", "used a skill from Ready Stance" |
| `Scenario.pins` | "against Pinned Enemies", Pin in "Immobilised": the client states which skills pin in their own stat sets, which are not read |
| `Scenario.declared` (uptime) and `Scenario.counts` (a count), #357 | states and counts with no source in the build, each with its reason in the condition's note (the reasons are in `condition_states.SCENARIO_STATES` and `SCENARIO_COUNTS`): Ambushing, Empowered, Ancestrally Boosted (these three apply to Attacks only: a Spell gets 0), Sprinting, Phasing, Parrying, Unbound, Arcane Surge, Onslaught, Zealotry, Iron Reflexes, Bleeding (on the player), ground states (Consecrated, Chilled, Ignited, Jagged), High Alert, Blood Boils, Open Weakness, Fully Broken Armour, "Arrow Hits at Close Range", "arrows that Fork", "Hits to Targets they Pierce"; counts: Rage, Combo, leaps, ammunition types, curses on you and on the enemy, poison on you, pierces and chains (apart), different spells and attacks cast, the share of Armour Broken |
| events (#357) | "been Heavy Stunned", "successfully Parried", "Blocked a Hit with a Blocking Skill", "collected a Fire / Cold / Lightning Infusion": `Scenario.events` names `been_heavy_stunned`, `parry`, `active_block`, `collect_infusion_fire`, `collect_infusion_cold`, `collect_infusion_lightning` |

Coverage counts a row whose conditions are scenario-only (space, movement, enemy kind, the declared events and, from #357, the declared states and counts above) as
`modeled_declared`, apart from `modeled` and not in the coverage number.
| `Scenario.stats`, `kill_rate`, `declared` | as before (`condition-uptime.md`) |

A wording whose input is missing has uptime 0 and basis "no source" with the input to give in the note.

## Model choices (for #135, continuing `condition-uptime.md`)

22. Low Life and Low Mana: upper bounds from damage with no recovery over the survival window (above).
23. An enemy state with a chance per hit is a stream of independent hit trials over the state's duration. Shock, chill, freeze and electrocute take their inherent chances
    and buildup from the elemental model, Heavy Stunned, Dazed and Pinned theirs from the stun model; blind, taunt, maim and hinder use the chances of the build's stats only
    (a floor: maim and hinder from skills are not read). Without the elemental or stun snapshot, or without `Build.enemy_level`, those states have no source and say why.
24. "Burning Enemies" is the ignite state (client: Burning "usually occurs because the enemy is Ignited"). "Affected by Elemental Ailments" is the union of ignite, shock, freeze and chill. "Stunned" is Heavy Stunned (the enemy's Light Stun is not modelled).
25. Counted pool conditions use one pass: the total of the build without the counted rows (the rows would feed the pool they count).
26. Several states of one cause (Ignited, Burning, Elemental Ailments) are independent conditions in the mixture; their joint probability is not.
27. The kill rate is the unconditioned dps over the life of one monster, one after another (no pack, no overkill, monster type and rarity multipliers not applied).
28. A condition on a skill type or on the worn items is 0 or 1; "while Shapeshifted" holds when the main skill is a Shapeshift skill.
29. Facts for the derivations come from the unconditioned score; a counted wording is discovered through `modifiers.record_requires` (a context
    manager that records what `bucket` sees; no result changes).
30. Enemy life states (#357): the hits to kill one monster of `Build.enemy_level` are ceil(life / average hit), life from DefaultMonsterStats (no overkill, no rarity multiplier: as 27).
    Full Life is the first hit. Low Life is the hits that land with the monster at or below 35 percent. An Opening Blow lands with the monster at or above the threshold of its
    rarity (KeywordPopups OpeningBlow: 65, 80, 90, 95 percent). The condition is the share of hits, which is what a hit bonus needs.
31. Self ailments (#357): the player's Ailment Threshold is half the Life (KeywordPopups AilmentThreshold) times 1 + `ailment_threshold_+%`. Ignite: Flammability stacks (each hit adds one for 8 s, up to 100 percent, KeywordPopups Flammability), so the chance per enemy hit is
    min(100 percent, (Fire taken / threshold) x 1/5 x (1 + the stacks held by earlier hits in 8 s)), a steady-state value that leaves out the ramp-up; Shock: (Lightning taken / threshold) x 1/4 (KeywordPopups Flammability and Shock), both times 1 minus the avoid chance (`base_avoid_*_%`: the stat that carries the client's text; `avoid_*_%` has no description in the client and is
    taken as derived from it, so it is not added: the executable's registration of it was not resolved). Chill and freeze come from `combat.elemental` with the player's threshold, durations (Chill 2 s, Freeze 2 s) and the same hit. The damage taken is the
    enemy profile's hit after resistance and armour; the hit rate is the profile's after evasion. Flat threshold stats and ailment immunity are not read. The state is
    1 - (1 - p)^n over the hits in its duration (the trial rule of 23). Shock does not stack.
32. Full Energy Shield, Full Mana and ES Recharge (#357): floors, as Full Life: full until the first enemy hit (ES) or the first use that pays (Mana); no regeneration between.
    A sustained mana cost or a Life cost leaves Mana full. The recharge starts a base delay (4 s, KeywordPopups ESRecharge, divided by 1 + `energy_shield_delay_-%`) after
    the last loss (the leech model's delay, #354, when it is on); regular hits every g seconds give it min(window, g - delay) of each gap, and 0 when g is at most the delay. "Not on Low Mana" is 1 minus Low Mana.
33. Leeching (#357): with the leech model on (`ClientScorer(leech=)`, #354) the build leeches a resource when its recovery report has a leech rate for it (damage types, scope and the enemy's leech resistance matched); without it the leech stat ids of the build decide. A hit of the skill starts one second of recovery (KeywordPopups Leech); the uptime is the chance of a hit in the last second when the build has a leech
    stat (life, mana or energy shield by the stat id; Life only for "Leeching Life"). The leech stat's damage types are not matched to the skill's, and recovery that stops at
    full pools is not modelled, so this is an upper bound.
34. Counts (#357): floor(total / N) of the unconditioned build. Item defences are the client base values of the worn piece (no local modifiers, no quality: a floor); "Armour and
    Evasion" is their sum; resistances are the capped totals; the lowest attribute is the minimum of Strength, Dexterity and Intelligence. Counts of recent events are whole
    events expected in the window (a lower bound). "For each different Spell / Attack you've cast" is a declared count (`distinct_spells`, `distinct_attacks`): the other skills a player uses are not in the build.
    A cap in the wording ("per Combo consumed, up to 40%", "per 20 Dexterity, up to a maximum of 12%") stops the row's total: `modifiers.resolve` limits the count to floor(cap / the row's value).
    "On Equipped Shield" counts a Shield base only; a Focus in the off hand has no Shield defences to count. Resistances above 75 and "you have" read the capped resistance: the executable's
    code for `cold_damage_+%_per_cold_resistance_above_75` (function RVA 0x26d1080, `cmp edi, 0x4b` then `edi - 0x4b` times the stat value) takes `edi` from the stat `cold_damage_resistance_%`
    (Stats row 0x12b), not from `uncapped_cold_damage_resistance_%`, which is a different stat; the other elements were not read (unresolved).
35. Declared states and counts (#357): where the build has no source and the client names none (stealth, empowerment, ground, rage, combo), the condition is 0 with basis "no source"
    until the scenario declares it (`Scenario.declared`, `Scenario.counts`); the row is then `modeled_declared`.
36. Fragments (#357): the stat text reader cut one condition into pieces ("against Enemies that are" + "on Full Life", "per 8 Armour" + "on Equipped Helmet", "while not" + "on Low Mana").
    `client_stats._join_fragments` joins the pieces of a fixed set of stems back into one wording, so a bare fragment is never read as a state (it used to leave "on Full Life" to read as the player's Full Life).

## Not derived (open wordings)

#357 started from 120 open wordings (283 occurrences, 120 of the 323 of #350). It derives or classifies all but 29 wordings (37 occurrences, counted per mod or passive unit
as the coverage map counts, scope wordings excluded; `scripts/check_open_conditions.py`). The 29 and what was searched for each (the client dump by `client_dump.py search`, and the
executable's strings) are in `docs/evidence/CONDITIONS-357/open-wordings.json`. They fall in four groups:

* Needs a fact the condition path does not carry yet (the client has the data): "per Charm", "per allocated Keystone" (the flask report and the keystone catalog hold them), "while no
  Mana is Reserved", "per 10 Unreserved Spirit" (reservations), "while you have no Life Flask uses left" (flask charges over the window), the three block counts ("per 1% / 2% / 5%
  Chance to Block (Attack Damage)", "per Overcapped Block chance": `ShieldTypes.Block` is in the dump, the armour bases snapshot does not hold it), "per Idol / non-Idol Augment in your
  Equipment", "per Red Socket", "per Grand Spectrum" (socketed and jewel names of the worn items).
* Runic Ward ("while on full / on Low / missing Runic Ward"): the client says Ward absorbs only fatal damage and regenerates 5 percent per second (KeywordPopups Ward) and that Low Ward is
  35 percent of the maximum (KeywordPopups LowWard); the Ward pool (base Ward of the worn pieces, `base_maximum_ward`) is not in the defence model.
* Stat texts the reader cuts that no join rule covers (parser artefacts, not conditions): "for Enemies" (4 rows, a bare fragment), the Shapeshift-to-Human text, "for Enemies Ignited by you
  permanently" with its second piece, "for Bone Spells remove 1 Defiler if able to", "for Spells which do not already consume Power Charges consume a Power Charge if able to".
* A value the wording does not carry: "per {0} Maximum Life" (the divisor is a stat value), "per 20 Dexterity, up to a maximum of 12%" (the cap is in percent of the row's value),
  "per 5% of maximum Life they have missing" (a minion's life), "for each second they have ever been Ignited by you" (time ever ignited, not tracked), scope wordings "for affected targets",
  "for Arrows", "with Weapons".

Self ailments of other kinds are derived above (ignite, shock, chill, freeze); the player's Bleeding and Poison are declared (the enemy profile has no bleed or poison chance).
Not derived and not wordings: the "Heavy Stunned Recently" of the player is a declared event (the stun model is the enemy's).

Bonus rows against Stunned, Dazed, Heavy Stunned and Pinned enemies: the lexicon reads `damage_+%_vs_dazed_enemies`, `critical_strike_multiplier_+_vs_stunned_enemies`,
`projectile_damage_+%_against_heavy_stunned_enemies`, `hit_damage_+%_against_pinned_enemies` and the like as a condition on a known wording, and `score_uptime` consumes
them now. Not read, and why: `physical_damage_%_to_gain_as_fire_vs_heavy_stunned` and the two "as extra cold / lightning vs dazed" stats (the lexicon has no subject for them,
and gain-as rows of passives and items have no consumer: the engine converts skill stats only); `melee_damage_+%_vs_heavy_stunned_enemies` (several different descriptions in
the client text); `damage_with_hits_is_lucky_vs_heavy_stunned_enemies`, `hits_cannot_be_evaded_vs_heavy_stunned_enemies`, `daze_on_hit_vs_enemies_at_full_life` (flags no
model reads); the "if you have Stunned an Enemy Recently" rows (no consumer for Area of Effect); the stats of the player being stunned.

## Oracle

PoB 0.26.0 (`runs/p12-dev`, `Pob2Engine`, never the MCP server) sets condition flags for what the character wears. `scripts/check_condition_derivations_pob.py` wears
10 variants of two weapon slots in PoB and in the engine (the engine's class of each base comes from the client by base name) and compares six wordings:
61 of 65 rows agree (`docs/evidence/P10-CONDITIONS/gear-rows.json`, `pob-gear-flags.json`), the 5 added rows being "per 10 Strength" at Strength 7, 14, 17, 26 and 27: PoB floors, as the engine does (model choice 25). The four differences are expected and stated: PoB treats a character
holding only a Wand, Staff or Sceptre as Unarmed, the client text says Unarmed means no Martial or Caster Weapon (CasterWeapon: Sceptres, Staves and Wands); PoB
does not count a Sceptre for "Maces or Sceptres", the wording does. The engine follows the client. PoB models no uptime, so the uptimes, counts, Low Life
and the states have no counterpart: `tests/unit/test_condition_derivations.py` states their expected values.

Real client (`scripts/check_condition_derivations.py`, `docs/evidence/P10-CONDITIONS/real-client.json`): a Witch with 12 nodes that carry these wordings, Fireball level 20, enemy level 82: the
conditions with their uptimes, the community score (every condition off) and the weighted score.

#357 (`scripts/check_conditions_357_pob.py`, same PoB, `docs/evidence/CONDITIONS-357/pob-counts.json`, `count-rows.json`): PoB counts "per N of your lowest Attribute", "per 1% Cold
Resistance above 75%" and "per N Armour / Evasion / Energy Shield on Equipped Helmet, Gloves, Boots, Shield" from the character. 19 of 19 rows agree: 12 client armour bases by name (PoB's
ArmourOn, EvasionOn and EnergyShieldOn of a plain item at default quality 0 equal the client base values; PoB gives a non-unique item 20 percent quality unless `main.defaultItemQuality`
is 0), 3 attribute totals (count 3, 2, 4 and the lowest attribute) and 4 resistance totals (counts 0, 0, 5, 15; the engine's capped reading comes from the executable, see model choice 34, and PoB agrees).
PoB models no uptime for the other new wordings: Leeching, Full Mana, Ignited, Opening Blows and the like are config checkboxes or not modelled there, so their expected values are in
`tests/unit/test_condition_states.py`. The enemy-life, self-ailment, resource and leech derivations come from client text, not from PoB.

## Coverage

`coverage_map.evaluated_condition` follows `uptime.classify`, so a wording counts as modeled only where `score_uptime` derives it (a test checks that
every wording that classifies also evaluates, with and without facts). A row whose conditions are scenario inputs only is `modeled_declared`, a separate bucket that
is not in the coverage number. Overall 21.21% to 27.06% (modeled 6122 to 7811, modeled_declared 0 to 107, conditional 2374 to 625).
#357: overall 30.00% to 30.27% (modeled 8661 to 8739, modeled_declared 107 to 231, partial 911 to 922, conditional 619 to 406; mods 37.94% to 38.20%, passives 41.89% to 42.55%).
Wordings that are derived only with the opt-in mana model (spells that cost Life, Full Mana, not on Low Mana, mana spent recently) make their rows `partial`, not `modeled`.
With the old collector text the derivations alone give 22.42%. The remainder is a collector fix, not a derivation: the collection read mods and nodes with the gem file's wording
("for Supported Skills" on 1310 occurrences, a condition the engine never sees); it now keeps the stat's own text for them (`docs/evidence/COVERAGE-MAP/README.md`).

## Tests

`tests/unit/test_condition_derivations.py` (snapshot parse and refusals, classification table, every classified wording evaluates, each family on facts with stated values,
end to end through `score_uptime` for gear, movement, Low Life, an enemy state, a counted pool, derived kills, recording of `requires`), `test_coverage_map.py`
(scope families), `test_condition_uptime.py` (unchanged), Python 3.10 and 3.12.

#357: `tests/unit/test_condition_states.py` (the /2 snapshot parse, each new family with worked values, the declared counts, the fragment join, end to end through `score_uptime` for
Leeching, Opening Blows and a counted Devotion), `test_condition_derivations.py` (classification table of the new wordings), `test_coverage_map.py`. Dev runs:
`scripts/check_conditions_357.py` (real client, `docs/evidence/CONDITIONS-357/real-client.json`), `scripts/check_conditions_357_pob.py` (PoB), `scripts/check_open_conditions.py`.
