# Unique jewels evidence (#380)

Spec: `docs/specs/jewels.md`, section "Unique and radius jewels". Steam build 27491293. Snapshot `catalog.unique_jewels/1`
`8ed593a0e49e561d9afd0dfe1ca226a440631615f87bec63c349d4f6da03a72c` (captured from the client; not committed).

| File | What it is |
|---|---|
| `audit.json` | `scripts/check_unique_jewels.py`: what every unique jewel mod changes on the real client snapshots, and how far each unit the coverage map calls modeled gets in a score |
| `exe-stat-loads.json` | the same script with `--exe`: the loads of every jewel-only stat in the executable |

```
python scripts/check_unique_jewels.py --install <PoE2> --tools <client tools> --collection <coverage collection> --json audit.json
python scripts/check_unique_jewels.py --exe <PathOfExileSteam.exe> --stats <Stats dump> --json exe-stat-loads.json
```

The first command returns 1 when a modeled unit is not reached.

## Can a build reach the modeled units

Every (mod, stat) pair is tried in the client's sockets, with the mod and with the mod short of that stat. 603 of 651 pairs change the build. The
other 48 are not counted: 46 missing and 2 partial (`base_number_of_zombies_allowed` and `base_number_of_skeletons_allowed` on
`MaximumMinionCountUnique__1__`, 0 in the client). All 235 units counted as modeled (231) or declared (4) are reached.

A level 90 Witch with Arc and no gear is then scored with and without the stat:

| Result | Units | Meaning |
|---|---|---|
| number | 102 | a number of the score moves |
| applied | 30 | a row the score applied changes, no number of this build does |
| raw | 103 | only the build's stats change: the stat needs a weapon, skill, condition or score method this build does not use |

The `raw` units were not shown moving a number here. They rest on the reader the coverage map names for the stat. All score methods take the
build after the jewels are folded into the passives, so that reader sees them as it sees a passive's stats.

Before this change the raw stats of `score_ailments`, `score_delivery`, `score_stun` and `score_elemental` left out `Build.jewels`.

## Grand Spectrum

The same build with 0 to 3 jewels. The count comes from the jewels, so the gain is quadratic.

| Mod | Number | 0 | 1 | 2 | 3 |
|---|---|---|---|---|---|
| `IncreasedDamagePerStackableJewelUnique__1` | dps | 305.20 | 350.98 | 488.32 | 717.22 |
| `CriticalStrikeChancePerStackableJewelUnique__1` | dps | 305.2 | 311.5 | 330.4 | 361.9 |
| `MaximumLifePerStackableJewelUnique__1` | life | 1197 | 1254 | 1425 | 1710 |
| `AllResistancePerStackableJewelUnique__1` | elemental resistances | -50 | -43 | -22 | 13 |

## Radius check

`scripts/check_unique_jewels_pob.py` compares the passives in a radius with PoB 0.26.0 (check only). 60 sockets x 12 radii: 633 of 720 sets are
equal. The other 87 sets differ by 100 passives in all, each at most 5.1 from the edge of the radius. The client's distance list decides.

## Coverage

One cached collection, main at 1c38afe.

| | Before | After |
|---|---|---|
| `jewel unique` (622 units) | 186 modeled (29.90%), 4 declared, 16 partial, 18 conditional, 398 missing | 231 modeled (37.14%), 4 declared, 70 partial, 15 conditional, 302 missing |
| mods (13217) | 5192 (39.28%) | 5247 (39.70%) |
| overall (28867) | 9092 (31.50%) | 9147 (31.69%) |

10 of the 55 are outside the group: The Adorned and the granted notables on item uniques (5), radius size and effect affixes of normal jewels (5).
The minion stats on unique jewels went from modeled to partial: no score method scores a minion with the build's stats.

## Searches

* The stat index constants were searched in the instructions of the executable and in the decompiled functions, with stats of known readers as control.
* `local_unique_jewel_notable_passive_in_radius_does_nothing` and `unique_jewel_grants_x_voices_jewel_sockets`: no reader. Among the client
  tables only `Mods`, `ModType` and `Stats` name them.
* `local_unique_jewel_alternate_tree_seed`: read by the jewel's text only (function 0x9ae5f0).
* `local_unique_jewel_break_timeless_jewel_calculators`: seeds the draw of conquered passives (0x22cf25f). It is 0 in every row of `Mods`, so the
  value of an item comes from the server.

## Open

* Drawn conquered passives must be declared by the build.
* Notables a jewel names by hash (`local_historic_jewel_override_*`, 0 in `Mods`) and Zarokh's Gift are refused.
* What minions gain from passives applied to them, and minion stats, are not scored.
* Prism of Belief (skill level) scores only with `round3=True`, so it is partial. The coverage map does not know the round 3 readers in general.
* Stats the jewels give that no score reads (keystones, conquered passives, Elemental Hit, Ground Slam, totem life and more) stay missing or partial.
