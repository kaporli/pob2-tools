# Skills that detonate after a delay (#333)

Rules: `docs/specs/open-skills.md`, "Delayed blasts". Steam build 27491293. From the repository root, `PYTHONPATH` = `pob2-optimizer` and `scripts`:

```
python scripts/check_fused_skills.py --install $game --tools $tools --json docs/evidence/FUSED-SKILLS/moving.json   # about 80 s, after refused_skills.py
```

`moving.json` lists for each scored skill of the client types DetonatesAfterTime and Detonator which of its own stats change a number: `hit` in `score`,
`delivery` in `score_delivery` over a row of targets, `tried_*` all that were changed. `opened`: the skill scores only with the open skills snapshot.
The coverage map calls a stat modeled only when it is in one of the two lists. The script also sweeps speed, delay, limit and cooldown recovery: no
sweep lowers a score.

## Score of one bare build (dps, target without defences)

| Skill | Level | open_skills off | on | Uses / blasts per second |
|---|---|---|---|---|
| Earthquake, one-hand mace | 1 | 3.78, the slam alone | 11.09 | 1 / 0.5 |
| Earthquake, one-hand mace | 20 | 11.80, the slam alone | 66.44 | 1 / 1 |
| Earthquake, two-hand mace | 20 | 16.52, the slam alone | 104.52 | 0.97 / 0.97 |
| Explosive Spear | 1 | refused | 5.44 | 0.4 / 0.4 |
| Explosive Spear | 20 | refused | 56.89 | 1.2 / 1.2 |
| Explosive Spear, 1 Frenzy Charge | 20 | refused | 91.54 | 1.28 / 1.28 |
| Pestilent Volley | 20 | 5.54, the impact alone | 11.08 | 1.12 / 1.12 |
| Frost Bomb | 20 | 56.07 | 56.07 | 0.17, held by the cooldown |

## Check against PoB 0.26.0

Hit of each stat set at level 20 on plain bases: Earthquake 1 and 2 (both mace classes), Explosive Spear 1 to 3, Pestilent Volley 1 and 2, Frost Bomb,
Explosive Grenade. With PoB's default item quality (20%) taken out, the damage ranges agree within its rounding to whole numbers. Frost Bomb is 1.30
times ours in PoB, which fits the Elemental Exposure of the skill itself (not traced in PoB; ours names those stats as unread). The use rates agree. PoB shows one stat set at a time and its
modules name none of the limit stats, so there is no PoB number for the rate of the blasts.

## Measured by hand

- `cannot_poison` of Pestilent Volley: `score_dot` with 100% chance to Poison gives 5.54 with the flag and 6.85 without it.
- Supports in `score_supported`: Long Fuse lowers Earthquake (two-hand, level 20) from 99.9 to 93.4 dps and raises Frost Bomb by its 30%, as the cooldown is
  still the longer time. Tremors on Earthquake gives 74.2: its aftershocks repeat the slam, its damage penalty also hits the one blast that is counted.

## Searched and not found

- What happens when Explosive Spear or Toxic Growth goes over its limit (`number_of_remote_spear_mines_allowed`, `virtual_poisonbloom_arrow_bloom_limit`):
  the stat index and the decompiled code have the calculation of the limit and no reader of it.
- How many of the small grenades of Cluster Grenade hit one target: the tables give the number and no spread that settles it.
