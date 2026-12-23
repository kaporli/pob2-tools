# Unique jewels evidence (#380)

Spec: `docs/specs/jewels.md`, section "Unique and radius jewels". Steam build 27491293. Snapshot `catalog.unique_jewels/1`
`447f62bff4927eadb20c9d0ae11c032f41968143d60b68c6df5e34a717803b77` (captured from the client; not committed).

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

Every unit counted as modeled or declared (285 of the group, 12 others the jewel model or the block model reads on a radius jewel) is then scored
with and without the stat, first with a level 90 Witch, Arc and no gear, then with the build and score method that fit it (`cases`, `methods`:
four spells, the basic attack of every weapon class alone, with a shield and with two weapons, and the score methods below). The audit scorer has
`round3=True`, supports and passives v4 and these opt-ins: unique jewels, leech, sustain, conditions, uptime, stun, elemental, flasks, spirit,
buffs, curses and warcries, ailments, skill damage over time, damage over time rules, block, damage conversion, minions, open skills, gem levels,
ascendancy, socketables, item properties. The run
fails when a unit moves no damage or survival number. Lists of read stats, coverage, digests and steps on the way do not count. All 297 move one:

| Score method that shows it first | Units |
|---|---|
| score | 173 |
| score_uptime | 28 |
| score_elemental | 17 |
| score_dot | 14 |
| score, body armour | 13 |
| score, conditions declared | 6 |
| score_uptime, conditions declared | 6 |
| score_dot_taken | 5 |
| score_uptime, charges on kill | 5 |
| score_block, Parry | 4 |
| score, capped resistances | 4 |
| score_block | 3 |
| score, life flask | 3 |
| score_deployed, 20 hits a second on a totem | 3 |
| score_cursed | 2 |
| score_stun | 2 |
| score_curses | 2 |
| score_minions, skeletons | 2 |
| score_deployed | 2 |
| score_minions | 1 |
| score, leech | 1 |
| score, four Spirit skills | 1 |

"conditions declared" means that the states the stat names (leeching, a chilled enemy, bleeding) are declared to hold. What the build wears or uses
is never declared, except a wielded Staff: the weapon catalog has no Staff base. Those two units count as declared.
The life of a totem moves the dps only when totems die faster than they are placed: 20 hits per second on one totem are declared for it.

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

## With gem levels, ascendancy and item properties

`together` in the audit: one Witch3 and one Warrior1 build with all the opt-ins on. Every rule is reached a second way that uses it once, and both
numbers are equal.

| Rule | Number | Second way |
|---|---|---|
| Prism of Belief, 3 levels of Arc | dps 519.55 | the gem at level 23 |
| Phylactery, 100% effect | dps 519.55 | the same jewel in two other sockets |
| maximum life per corrupted item | 1208 against 1197 life | the same change without jewels |
| small passive effect 50%, a jewel's own stat | dps 483.72 | no effect: a socket is no small passive |
| small passive effect 50%, 4 small passives with a radius stat of 2 | 12 | 8 x 1.5 |

This case showed that the number on Prism of Belief is the table's `Index`, which starts at 1, not a row number.

`score_trigger`, `score_triggered`, `score_empowered` and `score_impale` were run once on the live client with 12% spell damage on a jewel: the dps
rises in all four, and an unknown unique name refuses all four.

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

One cached collection, main at af467e27 (before) and this branch (after).

| | Before | After |
|---|---|---|
| `jewel unique` (622) | 220 modeled (35.37%), 4 declared, 50 partial, 9 conditional, 339 missing | 267 modeled (42.93%), 8 declared, 99 partial, 7 conditional, 241 missing |
| mods (13217) | 6907 (52.26%) | 6966 (52.70%) |
| overall (28867) | 11997 (41.56%) | 12056 (41.76%) |

In the group 55 units are newly modeled and 8 are corrected down: +47. Outside it 12 are new: The Adorned and the granted notables on item
uniques (5), radius size and effect of rare jewels (4), block and Parry in a radius (3). +59 in all. A radius counts as its worst stat does.

| Family | Units | Before | After |
|---|---|---|---|
| area, range and geometry | 1033 | 360 (34.85%) | 409 (39.59%) |
| item properties | 555 | 304 (54.77%) | 311 (56.04%) |
| block, parry and active defence | 462 | 284 (61.47%) | 289 (62.55%) |
| charges and resource economy | 1019 | 332 (32.58%) | 335 (32.88%) |
| damage scaling and elemental rules | 2538 | 2199 (86.64%) | 2201 (86.72%) |
| stun, pin and crowd control | 867 | 521 (60.09%) | 522 (60.21%) |
| accuracy, hit chance and weapon rules | 1188 | 876 (73.74%) | 873 (73.48%) |
| critical strikes | 425 | 359 (84.47%) | 357 (84.00%) |
| skill timing | 1244 | 533 (42.85%) | 531 (42.68%) |
| minions and companions | 1873 | 60 (3.20%) | 59 (3.15%) |

The 49 units in "area, range and geometry" are jewel radius and passive effect stats, not skill areas.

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
* Stats the jewels give that no score reads (keystones, conquered passives, Elemental Hit, Ground Slam and more) stay missing or partial.
