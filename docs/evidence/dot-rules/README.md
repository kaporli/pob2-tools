# Damage over time rules evidence (#315)

Kind of evidence: static reads of the client (Steam build 27491293) and a dev run of the engine on its data. Path of Building is a check only (last section).
Spec: `docs/specs/dot-rules.md`. Snapshot `catalog.dot_rules/1`: SHA-256 `52eb6a8398cd240d7fd1c7442135bf7163b8c3330726b25a3ce2eccc0961cc95`.

## Why so few units counted

The ailment model of #328 was opt-in and `scripts/coverage_map.py` had no claim for it: 330 unmodeled units (284 in the three families) used
stats that model already read. The rest had no reader: more multipliers, critical hit and conditional forms, extra poisons, chance beyond 100
percent, Aggravated Bleeding, weapon stats, and every support without a hit stat, which the hit catalog refuses.

## Coverage

Both columns use one cached collection of the live client; the "main" column equals the committed record on main (df5cd8c).

| | main | with this change |
|---|---|---|
| bleeding and poison (659, now 660 units) | 4.55% (30) | 41.82% (276) |
| ignite and burning (371) | 8.63% (32) | 52.02% (193) |
| damage over time (317, now 371) | 26.18% (83) | 36.66% (136) |
| shock, freeze, chill and electrocute (1115, now 1060) | 28.43% (317) | 29.91% (317) |
| map, atlas and league content (490) | 27.14% (133) | 30.41% (149) |
| other (363) | 2.75% (10) | 3.03% (11) |
| overall (28867) | 32.17% (9287) | 33.82% (9764) |
| declared inputs, overall | 263 | 314 |
| partial, overall | 2138 | 2265 |

55 units leave the shock family, which held them for the word "ailment" only: damaging ailment stats and the damage over time of skills go to
"damage over time", Withered to "bleeding and poison". 31 units of general or elemental ailment stats (`ailment_effect_+%` 13,
`base_all_ailment_duration_+%` 5, `base_elemental_status_ailment_duration_+%` 4, `cannot_inflict_elemental_ailments` 4, five others) are `partial`: read
for Ignite, Bleeding and Poison only. They count when the elemental model claims them too (`combat.dot_rules.ALSO_ELEMENTAL`). Most of what is left
in "damage over time" is life and energy shield regeneration, damage over time taken, ground effects and area or movement stats of skills that
family rules put there.

With the runes, soul cores and idols read (against main 0087fc16): bleeding and poison 317 to 328 units, ignite and burning 236 to 249, damage over
time 160 to 162, overall 43.44% (12539) to 43.53% (12565). The stats of one kind of skill or weapon are read for both hands and stay
`partial` while the hit model refuses skills of that kind.

## Formulas

`scripts/check_dot_formulas.py` with the local table `dot-formulas.json` (not in the repository): each function a term of the model rests on reads
the stats the model gives that term, 0 missing.

Searched in the stat index by id and row and found in no code: 44 stats. 14 are `local_*` stats, read through their main and off hand alias. The
other 30 rest on their description text (model choice 10):

`aggravate_bleeding_on_attack_crit_chance_%`, `ailment_chance_+%_vs_rare_or_unique_enemy`, `apply_x_wither_on_hit`, `attacks_inflict_bleeding_on_hit`,
`bleed_chance_+%_vs_full_life_enemy`, `bleed_on_crit_%_with_spells`, `cannot_inflict_decay`, `cannot_poison_enemies_poisoned_by_non_necrotic_poison`,
`chance_to_poison_on_hit_can_apply_multiple_stacks`, `critical_hit_bleeding_effect_+%`, `critical_hit_damaging_ailment_effect_+%`,
`critical_hit_ignite_effect_+%`, `critical_hit_poison_effect_+%`, `ignite_effect_+%_against_frozen_enemies`,
`ignite_effect_+%_final_against_frozen_enemies`, `ignite_magnitude_+%_against_poisoned_enemies`,
`ignites_you_inflict_on_blinded_targets_deal_damage_+%_faster`, `no_extra_bleeding_damage_while_moving`, `number_of_additional_ignites_allowed`, `physical_damage_cannot_poison`,
`poison_duration_+%_per_poison_applied_recently`, `poison_on_melee_critical_strike_%`, `spells_have_x%_chance_inflict_withered_on_hit`,
`wither_duration_+%`, `wither_never_expires`, `wither_on_hit_chance_rollovercapped`, `withered_magnitude_+%`, `withered_on_hit_chance_%`,
`withered_on_hit_chance_%_for_every_100%_target_ailment_threshold_dealt_as_chaos_damage`, `withered_on_hit_for_4_seconds_%_chance`

`poison_chance_+%` (`client_dump.py search`): mods `AbyssModGlovesUlamanSuffixPoisonChance` and `AbyssModJewelPrefixPoisonChanceAndMagnitude`,
both of the UNVEILED domain, which the coverage map leaves out, and two monster stat sets. Read as the client does (model choice 11), only from `Scenario.stats`.

## Real scores

`real-score.json` (`scripts/check_dot_score.py`), level 90, skill level 20, against a level 82 enemy.

| Case | dps | hit | ailments | damage over time | Decay | coverage of the build's stats |
|---|---|---|---|---|---|---|
| axe_attack | 18.9 | 7.2 | 11.7 | 0.0 | 0.0 | 0.000 to 1.000 |
| axe_attack_crimson_assault | 17.5 | 7.2 | 10.4 | 0.0 | 0.0 | 0.000 to 1.000 |
| axe_attack_no_limits | 14.9 | 7.2 | 7.7 | 0.0 | 0.0 | 0.000 to 1.000 |
| axes_alternate_bleed_on_both | 14.9 | 7.2 | 7.7 | 0.0 | 0.0 | 0.000 to 1.000 |
| axes_alternate_bleed_on_first | 12.8 | 7.2 | 5.7 | 0.0 | 0.0 | 0.000 to 1.000 |
| axes_alternate_bleed_on_second | 12.8 | 7.2 | 5.7 | 0.0 | 0.0 | 0.000 to 1.000 |
| contagion_alone | refused: hit: no direct hit tag | | | | | |
| essence_drain | 719.0 | 264.2 | 0.0 | 454.8 | 0.0 | 0.125 to 0.125 |
| essence_drain_swift_affliction | 855.4 | 264.2 | 0.0 | 591.2 | 0.0 | 0.125 to 0.182 |
| essence_drain_withering_touch | 719.5 | 264.2 | 0.0 | 455.4 | 0.0 | 0.125 to 0.364 |
| essence_drain_wand | 790.9 | 290.6 | 0.0 | 500.3 | 0.0 | 0.300 to 0.300 |
| fireball | 378.1 | 370.6 | 7.5 | 0.0 | 0.0 | 0.125 to 0.875 |
| fireball_ignite_supports | 352.2 | 333.5 | 18.7 | 0.0 | 0.0 | 0.222 to 0.917 |
| fireball_swift_affliction_with_contagion | 472.4 | 370.6 | 7.8 | 93.9 | 0.0 | 0.125 to 0.750 |
| flame_wall | 375.9 | 296.6 | 4.8 | 74.5 | 0.0 | 0.125 to 0.875 |
| incinerate | refused: hit: missing payment components | | | | | |
| soul_extraction_alone | refused: hit: no direct hit tag | | | | | |
| soulrend_decay | 315.3 | 93.6 | 0.0 | 195.0 | 26.7 | 0.125 to 0.111 |

* Swift Affliction multiplies Essence Drain's damage over time by 1.3, its `support_rapid_decay_damage_over_time_+%_final`.
* A wand with 10 percent more spell damage multiplies Essence Drain's hit and its damage over time by 1.1.
* Coverage falls where a stat that may change the damage over time is not read (`DotScore.unread`): the spread stat of Contagion, in the two cases that list it.
* The axe cases read a weapon's own bleeding chance (25 percent), a one handed row, a row per 12 Intelligence, a row per Power Charge and the
  Crimson Assault keystone (passive 9085).
* The alternating axes give one score whichever hand holds the bleeding chance, and with it on both the score of the one axe (`axe_attack_no_limits`).
* The refusals come from the hit model: Contagion and Soul Extraction have no hit, Incinerate has no cost row it reads.

## Reproduce

```
python -m pob2opt.catalog.ailments --install <game> --tools <tools> --out <file>
python -m pob2opt.catalog.dot_rules --install <game> --tools <tools> --out <file>
python scripts/check_dot_formulas.py --index <stat_index.sqlite>
python scripts/check_dot_score.py --install <game> --tools <tools> --ailments <hash> --dot-rules <hash> --json docs/evidence/dot-rules/real-score.json
python scripts/coverage_map.py --cache <dir> --json <file>
```

## Path of Building, as a check only

`scripts/check_dot_rules_pob.py` gives this model PoB's own hit and compares 18 ailment rows and 7 rows of Contagion (`pob-results.json`, PoB 0.26.0):
21 of 25 agree. The other four, looked up in the client:

| Row | Engine | PoB | Client |
|---|---|---|---|
| Bleeding chance 10% with 50% increased | 15% | 10% | the bleeding chance function reads `bleed_chance_+%` (0x27b7ac0) |
| Bleeding chance 7% with 20% increased | 8% | 7% | the same, cut to a whole percent |
| Bleeding, 30% increased magnitude with critical hits | 50.04 | 62.60 | the text limits it to critical hits; PoB gives it to every instance |
| Ignite, 30% increased magnitude with critical hits | 74.92 | 71.76 | the same text; PoB gives it to no instance |

No code reference to the critical hit magnitudes was found (docs/specs/dot-rules.md, choice 10), so those two rows rest on the text. The damage over time
rows differ by up to 0.01%: the client rounds to a whole number per minute and to whole percents, PoB does not.
