# Ailments, damage over time and Decay (#315)

Spec: `docs/specs/ailments.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-results.json` | PoB hit ranges, crit, speed, ailment chance, duration, stack potential, stacks allowed, damage per second, DoT totals and Decay inflicted for 33 variants of Fireball and Contagion (level 20) |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_ailments_pob.py`): 33 of 33 agree; `wording` records for each mod line whether it is the client's wording |
| `real-score.json` | `scripts/check_ailments_score.py`: the opt-in score on the real client snapshots (ignite from nodes, Decay with a consumer, all ailments with DoT and Withered), coverage before and after |
| `decay-sources.json` | the passive nodes (with values) and item mods of the client tables that carry a Decay or stacking-cap stat |

```
python -m pob2opt.catalog.ailments --install <PoE2 Steam dir> --tools <client tools> --out ailments.json
python -m pob2opt.catalog.skill_dot --install <PoE2 Steam dir> --tools <client tools> --out skill_dot.json
python scripts/check_ailments_pob.py --install <PoE2 Steam dir> --tools <client tools> --snapshot ailments.json --dot-snapshot skill_dot.json \
  --pob-results docs/evidence/ailments/pob-results.json --json docs/evidence/ailments/oracle-rows.json
python scripts/check_ailments_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot ailments.json --dot-snapshot skill_dot.json \
  --json docs/evidence/ailments/real-score.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <file>` (the `Pob2Engine` class, not the
MCP server; absolute paths; the script restarts the engine every 12 builds).

## Snapshot digests (identical on Python 3.10 and 3.12)

| Snapshot | SHA-256 |
|---|---|
| `catalog.ailments/1` (70 stat ids, buff rows, buffs per merge mode) | `91f155cc4b0f366c4f5d19f6ba0bc4d82502c7e9ab593ed8514a579dcef34edc` |
| `catalog.skill_dot/2` (1320 rows) | `77afac2b047e941eaa2f714f694bcd639ca87d4cf4efbd0884b9cd9be7838094` |

## Oracle result

The oracle checks the ailment layer on PoB's own hit: PoB gets the ailment mods on an amulet, and the engine gets PoB's pre-mitigation per-type minimum
and maximum, crit multiplier, crit chance, hit chance and speed, the same enemy and the client snapshots. The hit itself is not compared. Per row:
chance per hit, duration, stacks allowed, stack potential, the damage per second of one instance, enemy multiplier (DoT rows: damage per second and Decay inflicted), to
1e-9 relative. 33 of 33 rows agree. The ailment's whole damage per second is recorded (`dps`, `share` = engine / PoB, 0.73 to 1.0) but need not agree.

* ignite: base, magnitude, duration, chance increase, faster, fire resistance, all together; at enemy level 10 with and without an additional ignite
* bleed: 10 percent chance, with magnitude and duration, damaging-ailment magnitude, all-ailment duration; 30 percent chance (2 instances in 8 s)
* poison: chaos source, chaos and physical, duration with chaos resistance; +2 additional poisons (3 allowed); +1 additional doubled (4 allowed); 60 percent chance
* cold, chaos or fire also contributes to ignite or poison (4 rows)
* chaos DoT (Contagion level 20, 5635 a minute) and its Decay (2817 a minute: 46.95 a second): base, `damage_over_time_+%`, chaos DoT, `damage_+%`, chaos damage,
  spell damage, 25 percent chaos resistance, 20 percent increased Decay inflicted, all increases with 10 percent resistance
* the engine's Ailment Threshold at level 82 (71303) equals PoB's

The 4 rows with more than one instance (`overlap`) compare chance, duration and limit only: PoB counts the expected number of instances up to the
limit, the engine the strongest of those that last (spec, choice 3), which is at most as much.
No PoB row for bleeding "up to X times", necrotic poison, Decay consumption, Withered or damage taken over time: unit tests state those values.

## Real client run (`real-score.json`)

A Witch level 90 with Fireball level 20, six allocated nodes that carry ailment stats, against the natural level 82 monster. Hit 370.6 a second (coverage 1 of 8 units).

* `ignite_from_nodes`: ignite 7.48 a second added (1.58 percent chance per hit), 378.1 in all; coverage 7 of 8 (the poison magnitude node feeds an ailment
  that is not inflicted, so it is listed in `skipped`).
* `decay`: Contagion level 20 (DoT 93.9 and 46.95 Decay a second), Soulrend level 20 part 2 as the consumer (1778 Decay a second of capacity, 0.568 chaos
  per Decay, declared used all the time), Herald of Chayula level 18 (indicator 845, Dreamer's Wrath 1 chaos per Decay, amount consumed per hit not
  stated). Decay inflow is far below the capacity, so the consumer is busy 2.6 percent of the time and deals 26.7 a second.
* `all_ailments_dot_withered`: declared bleed and poison chances, types that contribute and 20 percent increased damage over time, Contagion level 20, 4 Withered stacks:
  ignite, bleed and poison all apply, DoT 135.24, 739.4 in all; coverage 8 of 8.

## Decay and stacking sources (`decay-sources.json`)

Skills with these stats are in the `catalog.skill_dot/2` rows (28 skills, 1320 rows; for example Contagion, Essence Drain and Profane Ritual inflict Decay,
Soulrend and Soul Extraction consume it, Herald of Chayula grants Decay on hit and Dreamer's Wrath deals damage per Decay consumed, Viper Strike and the
necrotic skills carry the stacking stats). Nodes: 13 with `decay_inflicted_+%`, 3 with `number_of_additional_poison_stacks`, one each with the doubling, the
100 Tribute form and Decay transfer from killed targets; item mods: 6 additional poison stacks, 2 increased Decay, one weapon that ignores the poison limit,
one Decay per 100 maximum Life.
