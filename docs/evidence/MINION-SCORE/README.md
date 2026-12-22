# Minion score evidence (#330)

Spec: `docs/specs/minion-score.md`. Steam build 27491293.

| File | Kind | Made by |
|---|---|---|
| `snapshot.json` | client data, `catalog.minion_model/2` | `python -m pob2opt.catalog.minion_model --install <install> --tools <tools> --out snapshot.json` |
| `exe-formulas.json` | static scan of the executable: the stats each registered minion formula loads, and the limits that take the temporary limit | `scripts/exe_minion_formulas.py` (`--check` compares) |
| `open-units.json` | the units of the family no score counts as modeled, by stat, status and reason | `scripts/minion_units.py` |
| `parity.json` | check against Path of Building 0.26.0 | `scripts/check_minion_score_pob.py` |
| `real-score.json` | the score on the live client: six cases with and without the nodes, and the companion state declared in the build, the scenario and both (counted once) | `scripts/check_minion_score.py` |

Searches without a result: `global_resummon_time_ms` and `global_companion_resummon_time_ms` are in Character.ot and in `Stats`, and
`scripts/exe_stat_loads.py` finds no `mov edx` load of either, so the client does not compute the revive time (the server does). The
Reviving popup says 8 seconds, the file 7500 ms: the score uses the file.

The check against Path of Building compares 368 fields of 24 scenarios: 356 are equal, 12 are the known evasion
difference of a type with an evasion ratio (docs/specs/minions.md). A first run differed on added attack damage in 4
scenarios. The client's formula (0x282a8f0) scales it by the variety's damage percent; the score had left that out and now follows it.
