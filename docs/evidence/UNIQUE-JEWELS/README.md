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

Every (mod, stat) pair is tried in the client's sockets, with the mod and with the mod short of that stat. 614 of 659 pairs change the build. The
other 45 are not counted as modeled.

Every unit counted as modeled or declared (277 of the group, 12 others the jewel model or the block model reads on a radius jewel) is then scored
with and without the stat, first with a level 90 Witch, Arc and no gear, then with the build and score method that fit it (`cases`, `methods`:
four spells, the basic attack of every weapon class alone, with a shield and with two weapons, and the score methods below). The audit scorer has
`round3=True`, supports and passives v4 and these opt-ins: unique jewels, leech, sustain, conditions, uptime, stun, elemental, flasks, spirit,
buffs, curses and warcries, ailments, skill damage over time, damage over time rules, block, damage conversion, minions, open skills. The run
fails when a unit moves no damage or survival number. Lists of read stats, coverage, digests and steps on the way do not count. All 289 move one:

| Score method that shows it first | Units |
|---|---|
| score | 172 |
| score_uptime | 28 |
| score_elemental | 17 |
| score, body armour | 14 |
| score_dot | 14 |
| score_uptime, conditions declared | 6 |
| score, conditions declared | 5 |
| score_dot_taken | 5 |
| score_uptime, charges on kill | 5 |
| score_block, Parry | 4 |
| score, capped resistances | 4 |
| score_block | 3 |
| score, life flask | 3 |
| score_cursed | 2 |
| score_stun | 2 |
| score_curses | 2 |
| score_minions | 1 |
| score, leech | 1 |
| score, four Spirit skills | 1 |

"conditions declared" means that the states the stat names (leeching, a chilled enemy, bleeding) are declared to hold. What the build wears or uses
is never declared, except a wielded Staff: the weapon catalog has no Staff base. Those two units count as declared.

## Units corrected

The map counted 8 units of the group as modeled that no build can use:

| Units | Stats | Why | Now |
|---|---|---|---|
| 4 | Wand damage, attack speed, critical chance and multiplier | the weapon catalog has no Wand base | partial |
| 1 | unarmed melee damage | the hit model refuses an attack without a weapon | partial |
| 1 | number of zombies | the client's range is 0 to 0 on this mod | partial |
| 2 | cast speed and spell damage with a Staff | the weapon catalog has no Staff base | declared |

Melee and one-handed stats need the opt-in `open_skills` for Spears (#391). With it every weapon class of `SKILLS` scores.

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

One cached collection, the merge stack at f14400c3 (before) and this branch (after).

| | Before | After |
|---|---|---|
| `jewel unique` (622) | 220 modeled (35.37%), 4 declared, 50 partial, 9 conditional, 339 missing | 269 modeled (43.25%), 8 declared, 100 partial, 7 conditional, 238 missing |
| mods (13217) | 6907 (52.26%) | 6968 (52.72%) |
| overall (28867) | 11857 (41.07%) | 11918 (41.29%) |

In the group 57 units are newly modeled and 8 are corrected down: +49. Outside it 12 are new: The Adorned and the granted notables on item
uniques (5), radius size and effect of rare jewels (4), block and Parry in a radius (3). +61 in all.

| Family | Units | Before | After |
|---|---|---|---|
| area, range and geometry | 1033 | 360 (34.85%) | 411 (39.79%) |
| item properties | 555 | 304 (54.77%) | 311 (56.04%) |
| block, parry and active defence | 462 | 284 (61.47%) | 289 (62.55%) |
| charges and resource economy | 1019 | 327 (32.09%) | 330 (32.38%) |
| damage scaling and elemental rules | 2538 | 2186 (86.13%) | 2188 (86.21%) |
| stun, pin and crowd control | 867 | 497 (57.32%) | 498 (57.44%) |
| accuracy, hit chance and weapon rules | 1188 | 876 (73.74%) | 873 (73.48%) |
| critical strikes | 425 | 356 (83.76%) | 354 (83.29%) |
| skill timing | 1244 | 525 (42.20%) | 523 (42.04%) |
| minions and companions | 1873 | 60 (3.20%) | 59 (3.15%) |

The 51 units in "area, range and geometry" are jewel radius and passive effect stats, not skill areas.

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
* What minions gain from passives applied to them is not scored.
* The skill level of a jewel (Prism of Belief) counts as the gem level model counts it: partial, 103 of 298 gems.
* A build that wears a Wand or a Staff scores, but it does not count as holding one: stats that name the class do not apply. Unarmed attacks are refused.
* The Time-Lost Diamond is refused for rare jewels like the Diamond. The client flags every Time-Lost base `not_for_sale`, so this is a choice.
* 37 radius affixes have spawn weight 0 on every base, so the model refuses them. Units other models count on them were left as they are.
* `small_passives_effect_+%` (ascendancy rule) on top of a jewel's own effect percent multiplies: unverified.
* `score_trigger`, `score_triggered`, `score_empowered` and `score_impale` score the build without the fold, where a unique or radius jewel is refused.
* Stats the jewels give that no score reads (keystones, conquered passives, Elemental Hit, Ground Slam and more) stay missing or partial.
