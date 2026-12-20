# Ailments and damage over time (#315)

Spec: `docs/specs/ailments.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-results.json` | PoB hit ranges, crit, speed, ailment chance, duration, stack potential, damage per second and the DoT totals for 24 variants of Fireball and Contagion (level 20, enemy level 82, no boss) |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_ailments_pob.py`): 28 of 28 agree; `wording` records for each mod line whether it is the client's wording (24 of 28 are) |
| `real-score.json` | `scripts/check_ailments_score.py`: the opt-in score on the real client snapshots, coverage before and after |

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
| `catalog.ailments/1` (49 stat ids) | `54ac4e06bd831253ce7c37a3c2c807d7abc3ac9fcd190ec2e84e0b4869f19e81` |
| `catalog.skill_dot/1` (680 rows) | `9dd65e735720eaac99c94aed2b7a16ce0df1970e5fd47db8a50d9b03d6de8af5` |

## Oracle result

PoB gets the hit and the ailment mods on an amulet; the engine gets PoB's own hit (pre-mitigation per-type minimum and maximum, crit multiplier,
crit chance, hit chance, speed) and the same enemy, so the ailment layer is compared, not the hit. Per row: chance per hit, duration, stack
potential, damage per second, enemy multiplier, all to 1e-9 relative.

* ignite: base, magnitude, duration, chance increase, faster, 25 percent fire resistance, all together; cold or chaos also contributes (4 rows with poison below)
* bleed: 10 percent chance, with magnitude and duration, damaging-ailment magnitude, all-ailment duration; 30 percent chance (3 instances in 8 s)
* poison: chaos source, chaos and physical, duration with chaos resistance; fire also contributes (2 rows); 60 percent chance
* chaos DoT (Contagion level 20, 5635 a minute): base, `damage_over_time_+%`, chaos DoT, `damage_+%`, chaos damage, spell damage, 25 percent chaos
  resistance, all increases with 10 percent resistance
* The engine's enemy Ailment Threshold at level 82 (71303) equals PoB's.

Rows with more than one instance (`overlap`) agree because both sides use the same estimate of the strongest of several (spec, choice 3).

## Real client run (`real-score.json`)

A Witch level 90 with Fireball level 20, six allocated nodes that carry ailment stats (ignite magnitude and duration, ailment chance, poison
magnitude, fire damage) against the natural level 82 monster. Hit 370.6 a second (coverage 1 of 8 units).

* `ignite_from_nodes`: ignite 7.70 a second added (1.58 percent chance per hit), 378.3 in all; coverage 7 of 8 (the poison magnitude node feeds an ailment
  that is not inflicted, so it is listed in `skipped`, not counted read).
* `all_ailments_dot_withered`: declared bleed and poison chances and types that contribute, a declared 20 percent increased damage over time,
  Contagion level 20 and 4 Withered stacks. Ignite, bleed and poison all apply, DoT 135.24 a second, 799.4 in all; coverage 8 of 8.
