# Stun, heavy stun, poise, daze and pin (#345)

Spec: `docs/specs/stun.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `stun-snapshot.json` | `catalog.stun/1`: GameConstants rows, popup numbers, poise threshold per level and per variety, rarity modifiers, object file values, stat ids |
| `pob-results.json` | PoB hit averages, crit, speed, Heavy Stun buildup, stun threshold, avoidance and durations for 17 variants of Fireball level 20 |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_stun_pob.py`): 21 equal, 3 known differences, 0 different |
| `real-score.json` | `scripts/check_stun_score.py`: the opt-in score on the real client snapshots, coverage before and after |

```
python -m pob2opt.catalog.stun --install <PoE2 Steam dir> --tools <client tools> --out docs/evidence/stun/stun-snapshot.json
python scripts/check_stun_pob.py --snapshot docs/evidence/stun/stun-snapshot.json --pob-results docs/evidence/stun/pob-results.json \
  --json docs/evidence/stun/oracle-rows.json
python scripts/check_stun_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot docs/evidence/stun/stun-snapshot.json \
  --json docs/evidence/stun/real-score.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <file>` (the `Pob2Engine` class,
not the MCP server; the script restarts the engine every 12 builds).

## Snapshot digest (identical on Python 3.10 and 3.12)

`catalog.stun/1`: `32ac52414240e4d5fd4a1741a04ec6979ab4cd3bed1fb26ee59da5cf5003e469`.

## Oracle result

Compared to 1e-9 relative: Heavy Stun buildup per hit (percent of the bar) on PoB's own hit for fire, physical, added cold (excluded), added
lightning and chaos, all types, 40 and 150 percent increased buildup, enemy levels 1, 30, 60 and 85; the player's stun threshold (base, 30
percent increased, +100, both) and avoidance (25). Known differences: configured enemy level 100 (PoB reads 85), Heavy Stun duration (PoB
0.35 s, client 2 s), player stun duration (PoB 0.528 s, client 500 ms).

## Real client run (`real-score.json`)

The scorer loads the action stats, so the rows use the client rules of `docs/specs/action-rules.md` (rule suffix `+stun+control`); no dps here moved.

A Witch level 90 with Fireball level 20 against the natural level 82 monster (poise threshold 236905), with allocated nodes that carry stun
stats. The Light Stun repeat rule (50 percent a stun in the past 4 s) is on: with the preset's fast, large hit the player is stunned
about 4.2 times a second at a chance of 24 percent, so the stunned share is 25.8 percent (it was 41.7 percent before the rule).

* `none_allocated`: enemy downtime 0.14 percent, the player stunned 25.8 percent of the time.
* `nodes`: six nodes (three of stun threshold, two of stun buildup, one more threshold); 4 of the 6 stats move units to applied (score
  coverage 0 to 4/7); the threshold nodes cut the stunned share to 20.9 percent; downtime 0.19 percent; time to death 0.6995 s against
  0.6982 s without the enemy's downtime (the community score).
* `state_bonus_nodes`: five nodes with bonuses against enemy states (nodes 2645, 13696, 20008, 21070, 21945) against a level 1 enemy with a
  declared 50 percent Daze chance and Pin: Heavy Stun uptime 73.9 percent, Daze uptime 96.4 percent. Four rows apply and count as read (three
  Damage rows, 20, 15 and 75, and one CritMultiplier 15); score coverage 0 to 4/5. The fifth
  (node 13696) is the mace one and stays unapplied without a mace.
* `nodes_daze_unique`: a declared 25 percent Daze chance against a unique enemy (poise x6): downtime 0.044 percent, time to death 0.6985 s.
