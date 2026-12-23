# Movement evidence (#370)

Spec: `docs/specs/movement.md`. Steam build 27491293. Sources: client tables, stat descriptions, Character.ot, the dodge roll's
timeline and motion files, and the executable (static analysis only).

| File | What |
|---|---|
| `real-score.json` | `scripts/check_movement_score.py`: route scores of a level 90 Witch on the live client snapshots, and `each_stat`: the route dps without and with each stat of the vocabulary alone. All 43 change it |
| `oracle-rows.json` | `scripts/check_movement_pob.py` (check only): the walking speed total against PoB 0.26.0, 9 of 9 rows; PoB rounds to a tenth of a percent, the client rule to a whole one |

`catalog.movement/2` SHA-256: `ec4c986e58122b1963516e589832f5ff9bd7c215ea5d89fb30722afe78f09ffa`. Reproduce:

```
python -m pob2opt.catalog.movement --install <PoE2 Steam dir> --tools <client tools>
python scripts/check_movement_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/MOVEMENT/real-score.json
python scripts/exe_movement_scan.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl
```

The scan checks each function the spec cites: it loads the stats its rule names, and the travel actions have the virtual functions named.
Everything was found on build 27491293. Its output is not committed.

## Moving while using a skill

* The multiplier has two consumers, the start and the release of an action, and both write the walking multiplier of the mover only. No
  damage, cost or defence function was found to read it. So the three skill stats change the distance covered while acting: they reach the
  score through `fight_units`.
* 215 of the player skills with these stats have -70%, a ramp of 160% per second and a lock of 50%; 45 have -50% with the same ramp and lock.
* The contact point sets the multiplier to its goal at once. With a lock of 50% and the contact at 50% that changes nothing.
* The hit model scores 89 of the 248 skills that have them (`docs/evidence/OPEN-SKILLS/census.json`), so they stay partial.

## Action speed and slows

* Searched: the full stat id list for action speed, slow, chill, hinder and potency, and the functions that load them. The play rate of the
  current animation is set from the action speed; the cooldown functions do not load it.
* `slows_have_no_potency_on_you_while_dodge_rolling` and `..._while_missing_ward` exist and have no player source.
* `base_leap_slam_maximum_distance_+%`: loaded by the reach function, no player source.
* `support_tangmazu_sprint_speed_+%`: no reference in the executable.

## Hand calculations against the live run

1. `best_far_slowed_potency` (300 units, a 30% slow half of the time, 40% reduced Slowing Potency): trunc(60 x -30 / 100) = -18, so the action
   speed averages 0.91. Roll: 7% increased and 5% less give +2; trunc(46 x sqrt 1.02) = 46 units in 1 / sqrt 1.02 / 0.91 = 1.08807 s. Sprint
   after the kill: 160 x 0.95 = 152, 37 x 1.52 x 0.91 = 51.178 units per second for the 2.91193 s left of the four, 149.03 units. Then 156 x
   0.95 = 148, 49.832 per second for the last 104.97 units, 2.10654 s. Sum 6.10654 s; the run gives 6.10654.
2. `leap_slam` (200 units, two hand mace of 0.833 s, 105% attack speed): reach 60 + 5 / 1.05 rounded = 65, a full leap (0.833 + 0.5) / 1.05 =
   1.26952 s. Three leaps, 195 units, 3.80857 s. The last 5 units at 200 / 5.3525 s = 37.366 per second, 0.13381 s. Sum 3.94238 s; the run
   gives 3.94238.
3. `fight_mobility` (60 units, 6000 to cover in the fight): penalty 95 x 0.75 = 71.25, so -29%; target 1 - 0.7 x 0.71 = 0.503, average (1 +
   0.503) / 2 = 0.7515. In the 105.8647 s of the fight 0.7515 x 36.26 x 105.8647 = 2884.75 units; the other 3115.25 take 85.914 s. 32,956 /
   (1.58983 + 105.8647 + 85.9142) = 170.431; the run gives 170.431.
4. The attack speed read for a travel skill, on a plain mace attack: 1.05 / 0.833 = 1.2605 per second, as the hit model times it.

## Dodge roll time: where it was found

* Tables: `client_dump.py search DodgeRoll`, `dodge_roll`, `animation_length`. The skill has `action_attack_or_cast_time_uses_animation_length`;
  its Animation row has no length.
* Executable: the roll's action (vtable 0x39ccf20) overrides the time factor (slot +0x7c0, 0x1df68f0), and 0x1d7b0a0 turns it into the play
  speed of the animation. `dodge_roll_sprint_minimum_time_ms` and `dodge_roll_use_held_speed_bonus`: no reference found.
* Animation data: `Character.act` maps DodgeRoll to `dodge_roll_*_01` of `base_dodge_roll.atl` (in the dump). Its rig `OneRig.amd` is not in
  the dump; the capture reads it from the installed bundles. Lengths and the lock are in the snapshot (`dodge_roll`).
* Check: the standing roll's own motion ends at 500 world units, which is 46 grid units (250 / 23 world units each), the skill's distance,
  and reaches it at the last of its 61 keys.

## Start of a charge

* `channel_start_duration_as_%_of_use_time`, `channel_skill_start_animation_duration_override_ms` and
  `channel_skill_start_animation_duration_multiplier_permyriad` (full id search): on none of ShieldChargePlayer, StampedePlayer and
  BearRampagePlayer. So the start animation is played in one use time.

## Still open

* Shield Charge `shield_charge_extra_distance`: loads found with `scripts/exe_stat_loads.py`, not traced.
* How often one use of a charge hits one target: not traced.

Nothing here is recorded as server-side.

## Coverage

The record on main 3c36a0b1 against this branch, both collected from the live client.

| | Before | After |
|---|---|---|
| Movement and travel | 121 of 576 (21.01%) | 133 (23.09%) |
| Block, parry and active defence | 289 of 462 | 296 |
| Damage taken, reflect and thorns | 644 of 760 | 647 |
| Shock, freeze, chill and electrocute | 591 of 1,054 | 593 |
| Overall | 12,413 of 28,867 (43.00%) | 12,437 (43.08%) |
| Balanced | 37.67% | 37.72% |
| Families mean | 40.91% | 41.03% |
| Modeled, declared | 886 | 888 |
| Partial | 4,212 | 4,208 |

383 of the 388 partial units of the family wait for the hit model to score the other 159 skills.

## Default unchanged

`scripts/check_client_score.py` records digest: `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5`, the same as before.
