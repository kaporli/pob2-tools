# Kind of the hit and projectile count (#361)

Rules: `docs/specs/hit-kind.md`. Build 27615557.

`proof.json` is written by the run below (about a minute). It scores every stat set of the census with each weapon class it can use, with a passive
that raises projectile or melee damage, and on declared layouts with an added projectile, an added arrow or arrows that pierce.

```
python scripts/check_hit_kind.py --install <PoE2 dir> --tools <client tools> --json docs/evidence/HIT-KIND/proof.json
```

- `proof`: per stat and skill, a score with the stat and the one without it. `coverage_map.py` claims a unit from this list only: `modeled` when projectile
  or melee damage shows it in the score itself, `modeled_declared` when only a layout does.
- `still`: skills with the stat where no run changed. They stay missing.
- `moved`: the numbers that differ from those by the types, as [by the types, by the stat set].
- `layouts`: the places (x, y, radius) of the three layouts, and every number of a bare build on them that differs, as [by the types, by the stat set] in
  `total_dps`. "open": the caller leaves the mode open. The table below is this list.
- `primary`: the primary target at (30, 0) with another one at (18, 12), nearer the character. 66 runs: each stat set whose hit is of another kind than its skill,
  mode open and contact. `differs` lists those where the primary target gets another number than by the types.
- `states`: the same for the Heavy Stun and Pin buildup of a hit (a share of the enemy's poise) and its shock chance.

## Unread stats of the two groups, before

824 units had "no engine reader for this skill stat": 494 projectile, 330 area. `unread-stats.csv` lists the 188 stats with their units, the skills, the modules that
already name them and the class: (a) changes hits, damage or timing on the target or on a declared layout, (b) the parameter of one or a few skills.

| Group | Class | Subject | Stats | Units | Now |
|---|---|---|---|---|---|
| Projectile | a | Kind of the hit and count | 8 | 115 | 39 modeled, 20 declared, 19 partial, 37 missing (skill not scored, or no run changed) |
| Projectile | a | Start point and direction | 5 | 151 | missing: they decide which target a path meets, and a layout does not know the start point |
| Projectile | a | Path, speed and range | 35 | 140 | missing: the same, and the flight model has no range |
| Projectile | a | Barrage of a grenade or crossbow | 5 | 20 | missing: the time between its shots is not built |
| Projectile | a | Reach of the action | 2 | 2 | missing |
| Projectile | b | One or a few skills | 44 | 66 | missing |
| Area | a | Reach, step and dash of the action | 21 | 210 | missing: which rule a skill uses is not known, see the spec |
| Area | b | One or a few skills | 68 | 120 | missing |

18 of the 37 are `base_is_projectile` on bow skills: `skill_can_fire_arrows` alone already makes the hit a projectile and fires the arrows, so no run changed.

Class (c), no effect on any score: none in these 824. Three stats on the same skills, counted in other groups, are recorded as non-scoring (58 units, `controls` in
`docs/evidence/STAT-CLASSIFICATION/README.md`). No stat qualified as server side: each has a reader, a text or a name of its own in the client.

Other modules name 20 of the stats already (column `named_in`), to refuse a skill or for another kind of skill or action. The coverage map knows of those
readers, and none covers a unit counted here.

## What changes against main

- Bare builds: 2399 census runs and 204 triggered skills are the same. Both reference digests are the same.
- Layouts (one target, two enemies, a pack of eight; the caller leaves the mode open): 17 numbers, all in `total_dps`. The primary target is as before.
- A second target nearer the character: the primary target is as before in 61 of 66 runs. Five were 0 and now score: Escape Shot, Lightning Rod, Siege Cascade,
  Tornado Shot and Vine Arrow, whose hit is a projectile though the skill has no such type, as a declared contact use.

| Stat set | One | Two | Pack | Why |
|---|---|---|---|---|
| Coiling Bolts 1 (also with mode contact) | refused to 379.87 | refused to 759.73 | refused to 1139.60 | added projectiles become splits, which the model has |
| Falling Thunder 1 | same | 38.82 to 77.65 | 38.82 to 310.59 | blast of a projectile skill: an area use. Can be too high: a cone in the client, a circle here |
| Crushing Earth 1 | same | 224.71 to 449.42 | 224.71 to 1123.55 | same |
| Volcano 1 | same | same | 218.03 to 654.08 | same |
| Cluster Trap 1 | same | 26.71 to 53.42 | 26.71 to 133.54 | same |
| Concussive Trap 1 | same | 37.59 to 75.18 | 37.59 to 225.54 | same |
| Concussive Trap 2 | same | 183.00 to 366.01 | 183.00 to 915.02 | same |

- A flight scenario that says how many projectiles connect (`connecting`) is refused for a hit that is no projectile (Volcano, Charged Slash 1). It scored on
  main. No run here has one.
- Heavy Stun of a bare build: 12 rows. A melee hit builds half as much again, so Blade Conduit, Righteous Descent and Tasalio's Charge gain it (0.52% to 0.78% of
  the poise per hit for the first) and the thrown parts of Charged Slash, Hammer of Ngamahu, and Guillotine Drop and Viridis' Wrath with a Bow lose it.
- With a stun, pin or shock stat for projectile or melee hits: 33, 12, 24 and 23 rows, the same skills in the same direction as the damage below.
- With projectile damage: 21 rows. Up for arrows and tornadoes without the type (Rain of Arrows 13.61 to 15.13, Tornado Shot 17.40 to 18.91), down for
  blasts (Concussive Trap 196.9 to 183.0, Volcano 235.6 to 218.0).
- With melee damage: 12 rows. Up for Blade Conduit (4.90 to 5.42) and Tasalio's Charge (25.74 to 28.45), down for the thrown parts of Charged Slash and for
  melee skills used with a Bow.
- With one more projectile: 26 rows. Down where the client keeps the count (the shards of Ice Shot 236.0 to 206.5, Freezing Salvo 29.0 to 14.5) or where the hit
  is no projectile, up for Stormblast Bolts (26.1 to 34.8), Vine Arrow, Tornado Shot. Molten Blast with a mace in each hand 51.9 to 103.8, too high by its unread
  attack speed.

## Check against PoB 0.26.0

Not a source. Same direction for the 15 projectile damage rows and the two melee rows of Charged Slash it can score, and the same count for Ice Shot, Molten Blast's
second set, Stormblast Bolts, Tornado Shot, Lightning Rod, Vine Arrow and Rain of Steel. Three differences, the client's rule kept:

- Blade Conduit gets no melee damage there: it asks the skill type, 0x26c2e00 does not.
- Molten Blast with two maces is not doubled there.
- Freezing Salvo gets one more projectile there; the client gives it a repeat.
