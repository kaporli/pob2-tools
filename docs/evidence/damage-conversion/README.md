# Damage conversion and penetration evidence (#376)

Kind of evidence: static reading of the client executable and runs of the engine on the live client (Steam build 27491293). No Path of Building data.
Spec: `docs/specs/damage-conversion.md`.

## Runs

| Command | Result |
|---|---|
| `scripts/check_damage_conversion_exe.py` | 217 stats: 186 loaded by the client's conversion, gain or penetration functions (6 through the main hand twin), 16 only tested for presence, 15 by none of them. The stat index of #374 agreed on the 215 of #403 |
| `scripts/check_damage_conversion_formulas.py` | 159 stats equal the client's translated formulas, 5 expected differences (see the spec), 26 read by no formula; 3000 random builds of 66 unconditional stats: 0 differ |
| `scripts/check_damage_conversion_score.py` | `real-score.json`, snapshot `59f5472b...`, 6002 skill rows, 16 supports, 10 support categories |

`real-score.json`: a Witch (level 90, Arc 20, lightning damage only) against a level 82 enemy with 40% elemental and 10% chaos resistance. `of_bare` is the dps over the
bare one.

| Case | `of_bare` | By hand |
|---|---|---|
| 8% lightning penetration | 1.1333 | (100 - 32) / (100 - 40) |
| 30% elemental penetration (support) | 1.5 | 90 / 60 |
| 15% chance to treat resistance as inverted | 1.2 | (0.85 x 60 + 0.15 x 140) / 60 |
| 15% of damage gained as cold, condition declared | 1.15 | same resistance |
| the same, condition not declared | 1.0, coverage 0 | |
| 40% of lightning gained as chaos (support) | 1.6 | 1 + 0.4 x 90 / 60 |
| 25% gained as cold, 50% less fire and lightning (support) | 0.75 | 0.5 + 0.25: the final type decides |
| 10% of physical damage gained | 1.0 | Arc deals no physical damage |

Same enemy, a Ranger with Lightning Arrow 20 (80% of physical converted to lightning by the skill) and a bow with a chaos implicit; ratios to the bow without the mod:

| Bow mod or support | Ratio |
|---|---|
| 30% elemental penetration with this weapon | 1.324 (1.324 on Ice Shot) |
| infinite lightning penetration on Shocked enemies: not declared, declared | 1.0, 1.432 (Ice Shot 1.0, 1.0) |
| 100% of physical gained as each element | 1.486: only the 20% the skill leaves physical is a source |
| 30% gained as fire against burning enemies (support): not declared, declared | 1.0, 1.2999 |
| Soul Core of 25% elemental penetration in the bow | 1.27 (1.27 on Ice Shot) |

A Witch with Fireball 20, 40% fire resistance, with the enemy debuffs (#378) also on; ratios to the plain score:

| Case | Ratio | By hand |
|---|---|---|
| Armour Break | 1.0 | no physical damage |
| Armour Break and 3% penetration of a node | 1.05 | 63 / 60 |
| Armour Break and Fire Penetration II (ignores, 120% cost), without and with the node | 1.6667 | 100 / 60 |
| -30% resistance; the same ignored | 2.1667; 1.6667 | 130 / 60; 100 / 60 |
| Brutality I and II; Esh's Radiance, Tul's Stillness and Xoph's Pyre | refused | one support of a category |

## "Up to N%" rows (`combat/modifiers.py`, `resolve`)

The old line stopped at `N // value` whole counts; the client takes `min(count x value, N)`. 17 stats reach the line. Value and cap in the client's data:

| Stat | Value | Cap |
|---|---|---|
| Curse magnitude per Impale | 2 | 20 |
| Bleeding magnitude per hit | 5 | 50 |
| Life and Mana regeneration per Minion | 5 | 40 |
| Attack damage per Minion | 5 | 80 |
| Stun threshold per hit | 10 | 100 |
| Impale magnitude | 4 | 40 |
| Spell damage per second shapeshifted | 10 | 80 |
| Fire damage per second Ignited | 1 | 10 |
| Life regeneration per Hazard | 10 | 30 |
| Damage per Hazard | 10 | 50 |
| Mana regeneration per Hazard | 10 | 30 |
| Attack speed per 20 Dexterity | 1 | 12 |
| Faster Ignite | 10 | 200 |
| Combo finisher | 8 | 40 |
| Movement speed per 600 Evasion | 1 | 75 |
| Ward regeneration per 2% | 1 | 100 |
| Soul Core movement speed per 15 Spirit | 1 | 40 |

Every cap is a whole multiple of its value, so old and new give the same maximum for all 17 and the default digest is `cdcf7014...` with and without the change. The change
only matters for a value scaled to one that does not divide the cap (15% at 3 steps, cap 40: 30 before, 40 now). The client caps the stat's total over all sources, the engine
each row: a difference only if two sources carry the same stat.

## The four conversion rules on the default path

`scripts/measure_conversion_digest.py`, result `default-digest.json`: each client rule put into the default conversion alone, then all together. 70 cases run, 45 scored: no
record changes and the digest stays `cdcf7014...`. The cases do not exercise the rules: their only conversion rows are one 80% physical to cold and one 80% physical to
lightning, without a gain, a second step or a total above 100%. The default code is unchanged.

## Coverage

One cached collection of the live client, analysed with the code of main 701f1e8 (it gives main's own record, 10225 units) and with this branch.

| | main | this branch |
|---|---|---|
| penetration and conversion, modeled units | 73 of 617 (11.8%) | 396 of 609 (65.0%) |
| overall, modeled units of 28867 | 10225 (35.42%) | 10588 (36.68%) |

421 units change, all from missing: 363 to modeled (323 in the family), 44 to conditional, 11 to partial, 3 to declared. 8 units leave the family: a unit that is
no longer missing is filed by its description. The penetration units of the family "armour break and enemy debuffs" stay with the debuffs model (#378, #393).
20 of the modeled units (19 stats) have a rule read off the description text; their reason says so.

### Second part (branch engine/conversion3)

Same method on a collection with #383, against the code of #403. 42 units change status: 9 to modeled (8 "while missing Runic Ward", 1 "against Electrocuted Enemies"), 28 to
declared (3 of them a critical damage stat of another family with the same Readied wording), 5 to partial. Overall modeled 9720 to 9729 of 28867.

193 units left the family because its search words matched them by accident (8 modeled, 7 declared, 6 partial, 1 neutral, 171 missing). No status changes with the move.
**The family's percent rises from 65.0% to 91.5% only because of the move: none of the 9 new units is in it.** They count for block and for shock, by the words of their ids. A
stat whose condition is now answered leaves "conditions and enemy states" for the family of its own words. Modeled units of every family that changes:

| Family | Owner | Before | After |
|---|---|---|---|
| accuracy, hit chance and weapon rules | #381 | 855 of 1196 (71.5%) | 855 of 1199 (71.3%) |
| area, range and geometry | #361 | 360 of 1033 (34.8%) | 360 of 1036 (34.7%) |
| armour break and enemy debuffs | #378 | 137 of 351 (39.0%) | 137 of 354 (38.7%) |
| auras, buffs and reservation | #351 | 215 of 1523 (14.1%) | 215 of 1524 (14.1%) |
| block, parry and active defence | #372 | 17 of 469 (3.6%) | 25 of 478 (5.2%) |
| charges and resource economy | #363, #375 | 271 of 1018 (26.6%) | 271 of 1022 (26.5%) |
| conditions and enemy states | #343 | 0 of 206 (0.0%) | 0 of 186 (0.0%) |
| critical strikes | #402 | 342 of 424 (80.7%) | 349 of 446 (78.3%) |
| damage scaling and elemental rules | #402 | 1754 of 2544 (68.9%) | 1754 of 2555 (68.6%) |
| damage taken, reflect and thorns | #316 | 437 of 785 (55.7%) | 437 of 792 (55.2%) |
| granted skills and slots | #373 | 15 of 436 (3.4%) | 15 of 439 (3.4%) |
| ignite and burning | #315 | 34 of 353 (9.6%) | 34 of 354 (9.6%) |
| item properties | #352 | 288 of 564 (51.1%) | 288 of 563 (51.2%) |
| life, mana and energy shield pools | #316 | 1049 of 1592 (65.9%) | 1049 of 1623 (64.6%) |
| light, visuals and other utility | #377 | 0 of 1266 (0.0%) | 0 of 1275 (0.0%) |
| movement and travel | #370 | 7 of 576 (1.2%) | 7 of 577 (1.2%) |
| penetration and conversion | #376 | 396 of 609 (65.0%) | 388 of 424 (91.5%) |
| projectiles, chain and fork | #361 | 156 of 985 (15.8%) | 157 of 1000 (15.7%) |
| shock, freeze, chill and electrocute | #344 | 327 of 1069 (30.6%) | 328 of 1073 (30.6%) |
| skill timing: cooldown, duration, speed, cost | #353 | 529 of 1244 (42.5%) | 529 of 1328 (39.8%) |
| triggers and meta skills | #329 | 74 of 1160 (6.4%) | 74 of 1155 (6.4%) |

On main d555512f, with everything merged since: overall modeled 12565 to 12577 of 28867, declared 967 to 1001, partial 4142 to 4148, conditional 179 to 139, missing
10112 to 10100. The family goes from 413 of 615 to 394 of 428; the units that moved count for critical strikes (394 of 474), block (299 of 471), skill timing (533 of
1330), damage taken (651 of 767) and the other owners named above.

### Live check of the conditions

`scripts/check_conversion_states.py`, result `states-score.json`: ratio of the dps with the
stat to the dps without it, natural level 82 enemy unless named.

| Case | Ratio | Condition as derived |
|---|---|---|
| 1% per 1% Chill magnitude, Ice Shot | 1.0 | the hit's Chill is below the minimum at level 82 and is ignored |
| the same, level 10 enemy | 1.3276 | Chill of 50%, always up |
| the same, Arc | 1.0 | no cold damage |
| 24% while missing Runic Ward, no Ward | 1.0 | never missing |
| the same, 200 maximum Ward (declared) | 1.091 | missing for 0.333 of the time |
| 1% per 3 Life cost, Arc | 1.0 | costs no Life |
| the same with Blood Magic | 1.27 | 81 Life a use, 27 counts |
| against Electrocuted enemies, Lightning Arrow | 1.0 | its lightning damage does not build Electrocution |
| skills used while Readied: not declared, half the uses | 1.0, 1.0071 | the scenario declares it |

The uptime score has no refusal in any case. `community_reasons` holds the static score's low coverage: it answers no condition.

## Not computed by the client

Searched by stat id and index in the executable (scan and stat index) and in the dump (`Stats`, stat sets, quality stats, panel stats, descriptions): the 31 stats of
`PRESENCE_ONLY` and `TEXT_ONLY` in the first script. Their rule is the description text.

## Open

As measured for the second part; on main d555512f 34 units of the family are not modeled.

Missing in the family (8 units):
* supports kept out by another unread stat (#379): Extraction, Uul-Netol's Embrace, Atalui's Bloodletting, Sandstorm, Fist of Kalguur, Sharpened Blades, Blazing Critical
* `chayulas_teachings_%_damage_to_gain_as_chaos` (#381): no text and no reader

Still conditional, counted in other families (8 units): Totem (3), Undead Minions (2), Curses on the target (2), Glory (1). Owners are in the spec.

Moved, still missing, owner named above:
* Life in place of Mana costs (26) and Life or Energy Shield cost gained (3): #353
* one defence converted to or gained as another (28): #316, formulas in a comment there
* damage from hits taken as a random element (4): #316; no reader in the executable by stat index (7839, 25113) or name

Not read: penetration from the highest uncapped resistance (0x27a9c70), per 15 Ascendance, per abyss jewel; Holy Flame and devotion conversion.

The enemy debuffs model of #378 (PR #393): a hit with penetration refuses an enemy that carries its state. Its ignored, treated-as and negated resistance rules replace the ones
here once it is merged; no client function gives the order of negation and penetration (0x272ddb0 only adds the chance up).
