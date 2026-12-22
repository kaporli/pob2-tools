# Curses and warcries (#368)

Spec: `docs/specs/curses-warcries.md`. Steam build 27491293. `catalog.curse_warcry/1` hash: see `snapshot` in `real-score.json`.

| File | What |
|---|---|
| `real-score.json` | `scripts/check_curse_warcry.py`: each curse and warcry scored on the client snapshots, and one before and after row per stat |
| `exe-stat-loads.json` | `scripts/exe_stat_loads.py`: indices and `mov edx` loads of 20 curse, mark and warcry stats |

```
export PYTHONPATH="pob2-optimizer;scripts"
python scripts/check_curse_warcry.py --install <PoE2 Steam dir> --tools <client tools> --json docs/evidence/curses-warcries/real-score.json
python scripts/exe_stat_loads.py --exe <PathOfExileSteam.exe> --stats <client dump>/tables/Stats.jsonl --json docs/evidence/curses-warcries/exe-stat-loads.json <stat ids of the file>
```

The check fails when a stat changes nothing. Each stat is tried from a passive node, from a worn client mod and in a support that carries it; only a stat
with neither a node nor a wearable mod is tried as a declared row.

## Coverage

| | Before (main at 1c38afe) | After |
|---|---|---|
| Family "curses, marks and warcries" as recorded | 13 of 559 (2.33%) | 120 of 674 (17.80%) |
| Same family with the warcry skills moved in, no new claim | 13 of 674 (1.93%) | 120 of 674 (17.80%) |
| "triggers and meta skills" | 74 of 1281 (5.78%) | 74 of 1166 (6.35%) |
| Overall modeled | 9092 of 28867 (31.50%) | 9200 of 28867 (31.87%) |
| Overall partial | 1325 | 1419 |
| Overall modeled_declared | 224 | 224 |
| Balanced | 26.34% | 26.76% |

Measured on a cached live collection; without the claims of this work it gives main's record (9092 modeled, 1325 partial).

* The units of 7 warcry skills (115) moved here from "triggers and meta skills": they carry `EmpowersOtherSkill` but are used by hand. That lowers this family's
  share from 13/559 to 13/674 before any claim, and raises the triggers family's share with nothing newly modeled there.
* A stat is `modeled` when `score_curses` applies it for any main skill. Warcry stats are all `partial`: the main skill must be a Melee Attack or Slam.
* `score_curses` needs two snapshots, `curse_warcry` and `buffs`. `curse_effect_+%` and the curse limit already act in `score()` with `buffs` alone.
* `empowered_attack_damage_+%` is read for the empowered uses and stays `modeled_declared` in the map.

## Searched and not found in the client

| Question | Searched | Result |
|---|---|---|
| When a player recasts a curse or a warcry | dump search `curse`, `warcry`, KeywordPopups `Curse`, `Warcry`, `Hex` | no rule; engine choices 1 and 5 |
| `warcry_count_power_from_enemies` | exe index 11082 | one byte match, no `mov edx` load; no effect found, not modeled |
| `mark_effect_+%` | exe index 12218 | 62 byte matches, no `mov edx` load; the reader may use another form, so this is open, not server-side |
| Curse on Hit support | dump search `curse on hit` | only the tutorial text `metadata/ui/ingamestate/tutorialpanel/curses.ui`; no such support gem in the coverage collection |
| `warcries_have_infinite_power` | exe index 11136 (load 0x1d98a58); dump: Stats and one ModType row | read by the client, on no mod or node in the collection; not modeled |

No item is recorded as server-side.

## Default unchanged

Parity `scripts/check_client_score.py` (command of `docs/evidence/P07/coverage-gap-cfbc04d/README.md`): records
`cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5`.
