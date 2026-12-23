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

Before and after on one cached collection (main at 701f1e8; #405, merged since, changes no unit); the record in `docs/evidence/COVERAGE-MAP/` is regenerated at the merge.

| | Before | After |
|---|---|---|
| shock, freeze, chill and electrocute | 321 of 1058 (30.3%) | 553 of 1058 (52.3%) |
| overall | 10277 of 28867 (35.60%) | 10510 of 28867 (36.41%) |
| mods, passives, skills, supports | 45.65, 48.53, 11.42, 13.82% | 46.64, 49.32, 12.09, 13.82% |

Expected on top: 5 trigger units (73 to 78 of 1166), Freeze-fed Energy. They come from the live collection, which was not rerun, so they are not in the table.

190 units are `partial`: 72 Slow Magnitude and Slowing Potency (Chill only), 74 player threshold, avoidance and duration (their Ignite or Stun side is not read here), 24
Immobilisation Buildup (Heavy Stun and Pin are in the stun model), 20 for one kind of skill (projectile, spell, one-handed, quarterstaff, fragment). 8 are `modeled_declared`
(a declared state). In the family 282 units are missing, 32 ignored, 6 neutral.

Overlap with the damage over time rules (#396, #405): of the 36 mod and passive units they left `partial` because they read only the Ignite, Bleeding and Poison side, 25 are
whole now, 7 stay `partial` (one kind of skill) and 4 stay `partial` because this model does not read them (`elemental_damage_also_contributes_to_...`,
`physical_damage_can_ignite_freeze_shock`, `spell_ailment_magnitude_+%_per_100_max_life_...`). 3 support units wait for #409.

`docs/evidence/COVERAGE-MAP/README.md` still says that Freeze-fed Energy is `partial` because the threshold modifiers are not applied. They are applied now, and it is
`modeled`.
