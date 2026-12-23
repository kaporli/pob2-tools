# Unique jewels evidence (#380)

Spec: `docs/specs/jewels.md`, section "Unique and radius jewels". Steam build 27491293. Snapshot `catalog.unique_jewels/1`
`8ed593a0e49e561d9afd0dfe1ca226a440631615f87bec63c349d4f6da03a72c` (captured from the client; not committed).

| File | What it is |
|---|---|
| `audit.json` | `scripts/check_unique_jewels.py`: what every unique jewel mod changes on the real client snapshots, and which number of which score each unit counted as modeled moves |

```
python scripts/check_unique_jewels.py --install <PoE2> --tools <client tools> --collection <coverage collection> --json audit.json
python scripts/check_unique_jewels.py --exe <PathOfExileSteam.exe> --stats <Stats dump>   # loads of every jewel-only stat, printed
```

## Can a build reach the modeled units

Every (mod, stat) pair is tried in the client's sockets, with the mod and with the mod short of that stat. 603 of 651 pairs change the build. The
other 48 are not counted as modeled.

Every unit counted as modeled or declared is then scored with and without the stat, first with a level 90 Witch, Arc and no gear, then with the
build and score method that fit it (`cases`, `methods`: four spells, the basic attack of every weapon class alone, with a shield and with two
weapons, worn armour, capped resistances, a flask, a Spirit skill, a curse, charges on kill, and the uptime, elemental, stun, curse and deployed
scores). The audit scorer has `round3=True`, supports and passives v4 and these opt-ins: unique jewels, leech, conditions, uptime, stun,
elemental, flasks, spirit, buffs, curses and warcries. The run fails when a unit moves no number.

@RESULT@

"conditions declared" means that the states the stat names (leeching, a chilled enemy, bleeding) are declared to hold. What the build wears or uses
is never declared, except a wielded Staff: the weapon catalog has no Staff base. Those two units count as declared.

## Units corrected

The map counted 25 units of the group as modeled that no build, or only some of the builds the stat names, can use. Now partial, except the Staves:

| Units | Stats | Why |
|---|---|---|
| 9 | minion damage, life, resistances and counts, Skeleton attack speed | no score method scores a minion with the build's stats |
| 7 | one-handed (4) and melee (3) weapon stats | the hit model refuses every Spear base |
| 4 | Wand damage, attack speed, critical chance and multiplier | the weapon catalog has no Wand base |
| 2 | totem damage | totems that use a socketed skill are not scored |
| 1 | unarmed melee damage | the hit model refuses an attack without a weapon |
| 2 | cast speed and spell damage with a Staff | the weapon catalog has no Staff base: declared |

Two jewel stats that give such a stat follow it: a claim is modeled only when every stat it gives is.

Wider kinds (attack, spell, area, an element) also hold skills the hit model refuses. They are counted as the map counts them everywhere (#391).

Before this change the raw stats of `score_ailments`, `score_delivery`, `score_stun` and `score_elemental` left out `Build.jewels`.

## Grand Spectrum

The first build with 0 to 3 jewels. The count comes from the jewels, so the gain is quadratic.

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

One cached collection, main at 116ce3d.

| | Before | After |
|---|---|---|
| `jewel unique` (622) | 189 modeled (30.39%), 6 declared, 16 partial, 14 conditional, 397 missing | 215 modeled (34.57%), 10 declared, 85 partial, 11 conditional, 301 missing |
| mods (13217) | 5254 (39.75%) | 5290 (40.02%) |
| overall (28867) | 9220 (31.94%) | 9256 (32.06%) |

In the group 51 units are newly modeled and 25 are corrected down: +26. Outside it 10 are new (The Adorned and the granted notables on item
uniques 5, radius size and effect of magic and rare jewels 5): +36 in all.

| Family | Units | Before | After |
|---|---|---|---|
| area, range and geometry | 1033 | 360 (34.85%) | 410 (39.69%) |
| item properties | 563 | 288 (51.15%) | 295 (52.40%) |
| charges and resource economy | 1019 | 265 (26.01%) | 268 (26.30%) |
| accuracy, hit chance and weapon rules | 1196 | 855 (71.49%) | 851 (71.15%) |
| critical strikes | 424 | 342 (80.66%) | 336 (79.25%) |
| damage scaling and elemental rules | 2544 | 1754 (68.95%) | 1753 (68.91%) |
| minions and companions | 1865 | 408 (21.88%) | 400 (21.45%) |
| skill timing | 1244 | 529 (42.52%) | 526 (42.28%) |
| totems, ballistae and banners | 683 | 45 (6.59%) | 43 (6.30%) |

The 50 units in "area, range and geometry" are jewel radius and passive effect stats, not skill areas.

The same overcount is left on units outside the group: 78 (melee 37, totem 27, one-handed 14), and the minion stats.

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
* What minions gain from passives applied to them, and minion stats, are not scored (#330).
* Prism of Belief: both stats reach `raw_stats`; the gem level model (#373) has to read them.
* Spears, Wands, Staves, unarmed attacks and totems with a socketed skill are not scored (#391).
* Stats the jewels give that no score reads (keystones, conquered passives, Elemental Hit, Ground Slam, totem life and more) stay missing or partial.
