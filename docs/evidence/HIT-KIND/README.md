# Kind of the hit and projectile count (#361)

Rules: `docs/specs/hit-kind.md`. Build 27615557.

`proof.json` is written by the run below (half a minute). It scores every stat set of the census with each weapon class it can use, with a passive
that raises projectile or melee damage, and on declared layouts with an added projectile, an added arrow or arrows that pierce.

```
python scripts/check_hit_kind.py --install <PoE2 dir> --tools <client tools> --json docs/evidence/HIT-KIND/proof.json
```

- `proof`: per stat and skill, a score with the stat and the one without it. `coverage_map.py` claims a unit from this list only: `modeled` when projectile
  or melee damage shows it in the score itself, `modeled_declared` when only a layout does.
- `still`: skills with the stat where no run changed. They stay missing.
- `moved`: the numbers that differ from those by the types, as [by the types, by the stat set].

## Unread stats of the two groups, before

824 units had "no engine reader for this skill stat": 494 projectile, 330 area.

| Group | Class | Stats | Units | Now |
|---|---|---|---|---|
| Projectile | Kind of the hit and count | 8 | 115 | 38 modeled, 38 declared, 20 partial, 19 missing (skill not scored, or no run changed) |
| Projectile | Start point, controls | 5 | 151 | non-scoring |
| Projectile | Path, speed and range | 35 | 140 | missing: they decide which targets are met; the flight model has no range and takes the order of the targets |
| Projectile | Barrage of a grenade or crossbow | 5 | 20 | missing: the time between its shots is not built |
| Projectile | Reach of the action | 2 | 2 | missing |
| Projectile | Parameter of one or a few skills | 44 | 66 | missing |
| Area | Reach, step and dash of the action | 21 | 210 | missing: see the spec |
| Area | Parameter of one or a few skills | 68 | 120 | missing |

The nine non-scoring stats have 87 more units in other groups or with another reason, 238 in all. Evidence: `docs/evidence/STAT-CLASSIFICATION/README.md`.

## What changes against main

- Bare builds: 2399 census runs and 204 triggered skills are the same. Both reference digests are the same.
- Layouts (one target, two enemies, a pack): 17 rows. Coiling Bolts (6) was refused and is scored: its added projectiles are splits. The others are
  blasts of projectile skills, an area use now: Falling Thunder, Crushing Earth, Volcano, Cluster Trap, Concussive Trap (both sets). Example: Falling Thunder on the
  pack 38.8 to 310.6 in total, the primary target as before.
- With projectile damage: 21 rows. Up for arrows and tornadoes without the type (Rain of Arrows 13.61 to 15.13, Tornado Shot 17.40 to 18.91), down for
  blasts (Concussive Trap 196.9 to 183.0, Volcano 235.6 to 218.0).
- With melee damage: 12 rows. Up for Blade Conduit (4.90 to 5.42) and Tasalio's Charge (25.74 to 28.45), down for the thrown parts of Charged Slash and for
  melee skills used with a Bow.
- With one more projectile: 26 rows. Down where the client keeps the count (the shards of Ice Shot 236.0 to 206.5, Freezing Salvo 29.0 to 14.5) or where the hit
  is no projectile, up for Stormblast Bolts (26.1 to 34.8), Vine Arrow, Tornado Shot. Molten Blast with a mace in each hand 51.9 to 103.8.

## Check against PoB 0.26.0

Not a source. Same direction for the 15 projectile damage rows and the two melee rows of Charged Slash it can score, and the same count for Ice Shot, Molten Blast's
second set, Stormblast Bolts, Tornado Shot, Lightning Rod, Vine Arrow and Rain of Steel. Three differences, the client's rule kept:

- Blade Conduit gets no melee damage there: it asks the skill type, 0x26c2e00 does not.
- Molten Blast with two maces is not doubled there.
- Freezing Salvo gets one more projectile there; the client gives it a repeat.
