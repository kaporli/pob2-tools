# Shock, chill, freeze and electrocute (#344)

Spec: `docs/specs/elemental-ailments.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-results.json` | PoB hit ranges, crit, speed, shock chance on hit and crit, shock duration and effect, freeze buildup and duration, the chill gate, for 12 variants of Arc and Frostbolt (level 20), enemy level 82 |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_elemental_pob.py`): 11 of 12 agree to 1e-9 relative, 1 differs by a rule the client states (`differs` gives the reason) |
| `real-score.json` | `scripts/check_elemental_score.py`: the opt-in score on the real client snapshots (a Witch with the passive nodes that carry the stats; a lightning skill, a cold skill, a lightning skill with electrocute allowed and an Electrified Impale explosion; a Rare enemy; the second Shock and Chill, hits that consume, a socketed core; the ailments the enemy's hits put on the player), coverage before and after, the survival effect |

```
python -m pob2opt.catalog.elemental_ailments --install <PoE2 Steam dir> --tools <client tools> --out elemental.json
python scripts/check_elemental_pob.py --snapshot elemental.json --pob-results docs/evidence/elemental-ailments/pob-results.json \
  --json docs/evidence/elemental-ailments/oracle-rows.json
python scripts/check_elemental_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot elemental.json \
  --json docs/evidence/elemental-ailments/real-score.json
python scripts/check_elemental_score.py --readers <stat_index.sqlite of scripts/exe_stat_index.py>
```

## The Freeze rate (#344)

Row `coea-fireball-frostbolt-rare-l20` of `docs/evidence/TRIGGERS/` (Frostbolt level 20, enemy level 20), Freezes per second:

| Engine | Rate |
|---|---|
| before: no rarity in the threshold (as Normal), no threshold modifiers | 0.179 |
| now, Normal enemy (78.1 percent of the bar per hit) | 0.0976 |
| now, Rare enemy (34.7 percent) | 0.0682 |
| now, Unique with 938 percent Poise Threshold, the oracle's default boss (1.387 percent; 1.337 to 1.440 with the share rounded down or up) | 0.0143 (0.0138 to 0.0147) |
| that boss without the threshold modifiers | 0.0161 |
| oracle | 0.0144 |

So the gap had three causes: the threshold modifiers, the rarity's Poise Threshold, and the enemy (the oracle's is a boss, the row was scored as a plain Rare). The
reference has the stacking rule too. Per hit the engine gives 1.3882 percent without the share byte and the
oracle 1.3879: the client cuts the level's row times the monster's percent to 5083 before the rarity (30498), the oracle rounds down after it (30503). The engine follows
the client. The oracle uses the same algorithm on the same inputs: its rate checks the arithmetic, it is not independent evidence. It keeps a fixed hit clock and counts the hit at
the thaw (one Freeze each 69.6 s); the engine averages over the phase of the hits (70.0 s).

## Searched and not found

Stat ids, `Stats` index and key words, in the dump and the executable: the server's rule for a hit's share of the threshold (the client receives one byte);
a reader of `ElectrocuteDuration`, `ElectrocuteDurationPlayer` and `hit_damage_electrocute_multiplier_+%`; a value of
`from_difficulty_life_and_poise_+%_final`; an encoder of the share byte; a table row with the base maximum of Shock magnitude (derived, spec choice 13); a reader of
`can_apply_additional_shock`, `can_apply_additional_chill`, `freeze_consumptions_+`, `base_consume_enemy_freeze_on_hit`, `base_consume_enemy_shock_on_hit` and
`chills_from_your_hits_cause_shattering` (the last command above repeats this search and fails when a reader appears); the value the buffs `additional_shock` and
`additional_chill` get.

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <absolute file>` (the `Pob2Engine` class, not the
MCP server; absolute paths, the engine changes the working directory; the script restarts the engine every 12 builds).

## Snapshot digest

| Snapshot | SHA-256 |
|---|---|
| `catalog.elemental_ailments/2` (151 stats, 58 skills with own ailment stats) | `bc25ae4f59390f9e0a8a786a3c054da976bb7e876f775fd2f4b6153803b1eca3` |

## Coverage

Before (main at e0f58c30) and after on one cached collection; the record in `docs/evidence/COVERAGE-MAP/` is regenerated at the merge.

| | Before | After |
|---|---|---|
| shock, freeze, chill and electrocute | 594 of 1058 (56.1%) | 586 of 983 (59.6%) |
| the same without the family move | 594 of 1058 (56.1%) | 596 of 1058 (56.3%) |
| area, range and geometry | 409 of 1037 (39.4%) | 419 of 1112 (37.7%) |
| overall | 12577 of 28867 (43.57%) | 12579 of 28867 (43.58%) |
| overall, discovered | 13408 (46.45%) | 13410 (46.45%) |
| mods, passives, skills, supports | 55.28, 58.11, 14.42, 25.13% | 55.29, 58.12, 14.42, 25.13% |

* `modeled`, 2 units: a maximum of Chill and one of Shock.
* `modeled_declared`, 1 unit: Lightning Conduit's bonus for a Shock another skill supplies.
* `partial`, 16 units: the second Shock (1) and the second Chill (2: the value the second one gets is not in the client), more Freeze consumptions (3), the lower trigger percent (2: not for Heavy Stun and Pin), hits that consume (4: other gains are not read), Primed
  (3: the skill's own buildup only), Glacial Cascade's bonus (1: the hit model refuses that part of the skill).
* 75 units with the words aftershock, shockwave or Frost Wall go to "area, range and geometry" (#361). No status changes with it. 10 of them are
  modeled, so that family's share falls.
* The stats of runes and cores were claimed before this branch although `score_elemental` read no sockets (`soulcore:250:bonded` and about 40 more). It reads them now, so the claims
  hold and the numbers do not move. `core_bonded` in `real-score.json` is such a core on the client's data.

`docs/evidence/COVERAGE-MAP/README.md` still says that Freeze-fed Energy is `partial` because the threshold modifiers are not applied. They are applied now, and it is
`modeled`.
