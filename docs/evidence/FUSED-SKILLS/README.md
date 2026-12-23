# Skills that detonate after a delay (#333)

Rules: `docs/specs/open-skills.md`, "Delayed blasts". Steam build 27491293. From the repository root, `PYTHONPATH` = `pob2-optimizer` and `scripts`:

```
python scripts/check_fused_skills.py --install $game --tools $tools --json docs/evidence/FUSED-SKILLS/moving.json   # about 80 s, after refused_skills.py
```

`moving.json` lists for each scored skill of the client types DetonatesAfterTime and Detonator which of its own stats change a number: `hit` in `score`,
`delivery` in `score_delivery` over a row of targets, `tried_*` all that were changed. `opened`: the skill scores only with the open skills snapshot.
`default_only`: it changes only a stat set that the snapshot refuses. The detonation time and the limit count only when they also change the score with two
weapons and that of a totem, where the skill can have them.
The coverage map calls a stat modeled only when it is in one of the two lists. The script also sweeps speed, delay, limit, cooldown recovery and
the projectiles of the grenades: no sweep lowers a score.

## Score of one bare build (dps, target without defences)

| Skill | Level | open_skills off | on | Uses / blasts per second |
|---|---|---|---|---|
| Earthquake, one-hand mace | 1 | 3.78, the slam alone | 11.09 | 1 / 0.5 |
| Earthquake, one-hand mace | 20 | 11.80, the slam alone | 66.44 | 1 / 1 |
| Earthquake, a one-hand mace in each hand | 20 | 11.80, the slam alone, one mace a use | 93.02 | 1 / 1 |
| Earthquake, two-hand mace | 20 | 16.52, the slam alone | 104.52 | 0.97 / 0.97 |
| Earthquake in one Ancestral Warrior Totem, two-hand mace | 20 | 11.01, the slam alone | 69.68 | 0.65 / 0.65 |
| Earthquake in three such totems | 20 | 33.03, the slam alone | 113.55 | 1.94 / 0.89 |
| Explosive Spear | 1 | refused | 5.44 | 0.4 / 0.4 |
| Explosive Spear | 20 | refused | 56.89 | 1.2 / 1.2 |
| Explosive Spear, 1 Frenzy Charge | 20 | refused | 91.54 | 1.28 / 1.28 |
| Pestilent Volley, one or two daggers | 20 | 5.54 | 5.54, the explosion alone | 1.12 / 1.12 |
| Frost Bomb | 20 | 56.07 | 56.07 | 0.17, held by the cooldown |

## Check against PoB 0.26.0

Hit of each stat set at level 20 on plain bases: Earthquake 1 and 2 (both mace classes), Explosive Spear 1 to 3, Pestilent Volley 1, Frost Bomb,
Explosive Grenade: 10 in all. PoB lists no explosion for Pestilent Volley: its second set there is the Gas Cloud, so the explosion has no check. With PoB's default item quality (20%) taken out, the damage ranges agree within its rounding to whole numbers. Frost Bomb is 1.30
times ours in PoB, which fits the Elemental Exposure of the skill itself (not traced in PoB; ours names those stats as unread). The use rates agree. PoB shows one stat set at a time and its
modules name none of the limit stats, so there is no PoB number for the rate of the blasts.

## Measured by hand

- `cannot_poison` of Pestilent Volley: `score_dot` with 100% chance to Poison gives 5.54 with the flag and 6.85 without it.
- Supports in `score_supported`: Long Fuse lowers Earthquake (two-hand, level 20) from 99.9 to 93.4 dps and raises Frost Bomb by its 30%, as the cooldown is
  still the longer time. Tremors on Earthquake gives 74.2: its aftershocks repeat the slam, its damage penalty also hits the one blast that is counted.

- `score_delivery` of Explosive Grenade (level 20, five targets in a row): 15.67 dps with 0, 2 or 4 extra projectiles. With 12 times the cooldown recovery the
  cooldown pays for two grenades per attack: 94.03 without extra ones, 188.07 with 2 or 4.

## Searched and not found

- A hit of the knife of Pestilent Volley as it lands: its contact method (0x1f9ad20) only lodges it with the second stat set and the delay, and no call from
  the projectile's collision (0x1cf8ad0) to the hit functions was found. Virtual calls are not excluded, so this is inferred.
- Whose list the aftershocks of a totem are on (0x229d430 resolves the object the skill instance names).
- What happens when Explosive Spear or Toxic Growth goes over its limit (`number_of_remote_spear_mines_allowed`, `virtual_poisonbloom_arrow_bloom_limit`):
  the stat index and the decompiled code have the calculation of the limit and no reader of it.
- How many of the small grenades of Cluster Grenade hit one target: the tables give the number and no spread that settles it.
