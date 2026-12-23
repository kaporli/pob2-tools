# Movement evidence (#370)

Spec: `docs/specs/movement.md`. Steam build 27491293. Sources: client tables, stat descriptions, Character.ot, the dodge roll's
timeline and motion files, and the executable (static analysis only).

| File | What |
|---|---|
| `exe-scan.json` | `scripts/exe_movement_scan.py`: the RVA where each listed function loads each stat of its rule, and the virtual functions of the travel actions |
| `real-score.json` | `scripts/check_movement_score.py`: route scores of a level 90 Witch on the live client snapshots |
| `oracle-rows.json` | `scripts/check_movement_pob.py` (check only): the walking speed total against PoB 0.26.0, 9 of 9 rows; PoB rounds to a tenth of a percent, the client rule to a whole one |

`catalog.movement/1` SHA-256: `97a2ed7d0b31d8632a0379f49b0d0c1eb27d2bf3af526bc9beb28ebe629e2ee5`. Reproduce:

```
python -m pob2opt.catalog.movement --install <PoE2 Steam dir> --tools <client tools>
python scripts/check_movement_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/MOVEMENT/real-score.json
python scripts/exe_movement_scan.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl
```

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

Measured offline with one cached client collection (taken at a168bd1) for both sides: main at 116ce3d and this branch with it merged.

| | Before | After |
|---|---|---|
| Movement and travel | 7 of 576 (1.22%) | 121 of 576 (21.01%) |
| Damage taken, reflect and thorns | 437 modeled | 438 |
| Item properties | 288 modeled | 289 |
| Overall | 9,214 of 28,867 (31.92%) | 9,330 (32.32%) |
| Balanced | 26.79% | 27.08% |
| Families mean | 26.65% | 27.23% |
| Partial | 1,421 | 1,833 |
| Modeled, declared | 230 | 256 |

Sprint stats are partial and movement speed per charge is declared (`Build.counts`), so neither counts as modeled. `COVERAGE-MAP` is not
regenerated here.

## Default unchanged

`scripts/check_client_score.py` records digest: `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5`, the same as before.
