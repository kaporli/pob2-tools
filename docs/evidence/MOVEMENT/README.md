# Movement evidence (#370)

Spec: `docs/specs/movement.md`. Steam build 27491293. Sources: client tables, stat descriptions, Character.ot and the executable (static
analysis only).

| File | What |
|---|---|
| `exe-scan.json` | `scripts/exe_movement_scan.py`: the RVA where each listed function loads each stat of its rule |
| `real-score.json` | `scripts/check_movement_score.py`: route scores of a level 90 Witch on the live client snapshots |

`catalog.movement/1` SHA-256: `SNAPSHOT`. Reproduce:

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
