# Movement evidence (#370)

Spec: `docs/specs/movement.md`. Steam build 27491293. Sources: client tables, stat descriptions, Character.ot and the executable (static
analysis only).

| File | What |
|---|---|
| `exe-scan.json` | `scripts/exe_movement_scan.py`: the RVA where each listed function loads each stat of its rule |
| `real-score.json` | `scripts/check_movement_score.py`: route scores of a level 90 Witch on the live client snapshots |
| `oracle-rows.json` | `scripts/check_movement_pob.py` (check only): the walking speed total against PoB 0.26.0, 9 of 9 rows; PoB rounds to a tenth of a percent, the client rule to a whole one |

`catalog.movement/1` SHA-256: `a1d371d37fd77f1c8cb89258c031a7f10412b2a776589f970d59b23cac16c57b`. Reproduce:

```
python -m pob2opt.catalog.movement --install <PoE2 Steam dir> --tools <client tools>
python scripts/check_movement_score.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/MOVEMENT/real-score.json
python scripts/exe_movement_scan.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl
```

## Searches for what is still open

* Dodge roll time. `client_dump.py search DodgeRoll`, `dodge_roll`, `animation_length`: the skill, its Animation row 296 (no length column),
  effect packs and mods; no duration. The animation files are not in the dump. Not shown to be server-side: the client plays the roll.
* Executable: the time factor at 0x1df68f0 is a virtual method; its callers were not traced.
* Shield Charge `shield_charge_extra_distance` and `shield_charge_acceleration_duration_ms`: loads found with `scripts/exe_stat_loads.py`, not
  traced. The acceleration duration is 0 in the player skills.

Nothing here is recorded as server-side.

## Coverage

Measured offline with one cached client collection (taken at a168bd1) for both sides: main at 00d4ba2 and this branch on top of it.

| | Before | After |
|---|---|---|
| Movement and travel | 7 of 576 (1.22%) | 121 of 576 (21.01%) |
| Charges and resource economy | 108 modeled | 118 |
| Damage taken, reflect and thorns | 437 modeled | 438 |
| Item properties | 284 modeled | 285 |
| Overall | 8,885 of 28,867 (30.78%) | 9,011 (31.22%) |
| Balanced | 25.77% | 26.08% |
| Families mean | 25.34% | 25.95% |
| Partial | 1,242 | 1,642 |
| Modeled, declared | 231 | 259 |

The recorded map of main at 00d4ba2 counts 8,891; the cached collection predates #369, and the cause of the 6 units was not checked. The gain was
also 126 on the code before #369 (8,860 to 8,986). `COVERAGE-MAP` is not regenerated here.

## Default unchanged

`scripts/check_client_score.py` records digest: `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5`, the same as before.
