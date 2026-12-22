# Shock, chill, freeze and electrocute (#344)

Spec: `docs/specs/elemental-ailments.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-results.json` | PoB hit ranges, crit, speed, shock chance on hit and crit, shock duration and effect, freeze buildup and duration, the chill gate, for 12 variants of Arc and Frostbolt (level 20), enemy level 82 |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_elemental_pob.py`): 11 of 12 agree to 1e-9 relative, 1 differs by a rule the client states (`differs` gives the reason) |
| `real-score.json` | `scripts/check_elemental_score.py`: the opt-in score on the real client snapshots (a Witch with the passive nodes that carry the stats; a lightning skill, a cold skill, a lightning skill with electrocute allowed and an Electrified Impale explosion; a Rare enemy; the ailments the enemy's hits put on the player), coverage before and after, the survival effect |

```
python -m pob2opt.catalog.elemental_ailments --install <PoE2 Steam dir> --tools <client tools> --out elemental.json
python scripts/check_elemental_pob.py --snapshot elemental.json --pob-results docs/evidence/elemental-ailments/pob-results.json \
  --json docs/evidence/elemental-ailments/oracle-rows.json
python scripts/check_elemental_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot elemental.json \
  --json docs/evidence/elemental-ailments/real-score.json
```

## The Freeze rate (#344)

Row `coea-fireball-frostbolt-rare-l20` of `docs/evidence/TRIGGERS/` (Frostbolt level 20, enemy level 20), Freezes per second:

| Engine | Rate |
|---|---|
| before: no rarity in the threshold (as Normal), no threshold modifiers | 0.179 |
| now, Normal enemy (78.1 percent of the bar per hit) | 0.0993 |
| now, Rare enemy (34.7 percent) | 0.0694 |
| now, Unique with 938 percent Poise Threshold, the oracle's default boss (1.388 percent) | 0.0143 |
| that boss without the threshold modifiers | 0.0161 |
| oracle | 0.0144 |

So the gap had three causes: the threshold modifiers, the rarity's Poise Threshold, and the enemy (the oracle's is a boss, the row was scored as a plain Rare). The
reference has the stacking rule too. Per hit the engine gives 1.3882 percent and the
oracle 1.3879: the client cuts the level's row times the monster's percent to 5083 before the rarity (30498), the oracle rounds down after it (30503). The engine follows
the client. The oracle uses the same algorithm on the same inputs: its rate checks the arithmetic, it is not independent evidence. It keeps a fixed hit clock and counts the hit at
the thaw (one Freeze each 69.6 s); the engine averages over the phase of the hits (70.0 s).

## Searched and not found

Stat ids, `Stats` index and key words, in the dump and the executable: the server's rule for a hit's share of the threshold (the client receives one byte);
a reader of `ElectrocuteDuration`, `ElectrocuteDurationPlayer` and `hit_damage_electrocute_multiplier_+%`; a value of
`from_difficulty_life_and_poise_+%_final`; values of the buffs `additional_shock` and `additional_chill`; a base maximum of Shock magnitude.

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <absolute file>` (the `Pob2Engine` class, not the
MCP server; absolute paths, the engine changes the working directory; the script restarts the engine every 12 builds).

## Snapshot digest

| Snapshot | SHA-256 |
|---|---|
| `catalog.elemental_ailments/2` (135 stats, 57 skills with own ailment stats) | `dbbd7761d2ac8690c933dd171c7fdda83445ff525809cc4f20f18d68ae971118` |

## Coverage

Before and after on one cached collection (main at df5cd8c); the record in `docs/evidence/COVERAGE-MAP/` is regenerated at the merge.

| | Before | After |
|---|---|---|
| shock, freeze, chill and electrocute | 317 of 1115 (28.4%) | 569 of 1115 (51.0%) |
| overall | 9287 of 28867 (32.17%) | 9539 of 28867 (33.04%) |
| mods, passives, skills, supports | 40.29, 45.04, 11.31, 10.92% | 41.32, 46.05, 11.97, 10.92% |

Expected on top: 5 trigger units (74 to 79 of 1166), Freeze-fed Energy. They come from the live collection, which was not rerun, so they are not in the table.

170 units are `partial` because the model reads a part of the stat: 72 Slow Magnitude and Slowing Potency (Chill only), 74 player threshold, avoidance and duration (the
Ignite or Stun side is in another model), 24 Immobilisation Buildup (Heavy Stun and Pin are in the stun model). 8 are `modeled_declared` (a declared state). In the family 339
units are missing, 42 ignored, 9 neutral; 118 of them are in it by their words only: aftershocks and Frost Wall (74) and damaging ailments (44).

`docs/evidence/COVERAGE-MAP/README.md` still says that Freeze-fed Energy is `partial` because the threshold modifiers are not applied. They are applied now, and it is
`modeled`.
