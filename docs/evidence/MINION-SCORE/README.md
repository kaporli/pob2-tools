# Minion score evidence (#330)

Spec: `docs/specs/minion-score.md`. Steam build 27491293.

| File | Kind | Made by |
|---|---|---|
| `snapshot.json` | client data, `catalog.minion_model/3` | `python -m pob2opt.catalog.minion_model --install <install> --tools <tools> --out snapshot.json` |
| `exe-formulas.json` | static scan of the executable: the stats each registered minion formula loads, and the limits that take the temporary limit | `scripts/exe_minion_formulas.py` (`--check` compares) |
| `open-units.json` | the units of the family no score counts as modeled, by stat, status and reason | `scripts/minion_units.py` |
| `parity.json` | check against Path of Building 0.26.0 | `scripts/check_minion_score_pob.py` |
| `real-score.json` | the score on the live client: twenty-four cases with and without the nodes, what each newly claimed stat changes, and the companion state declared in the build, the scenario and both (counted once) | `scripts/check_minion_score.py` |

Searches without a result: `global_resummon_time_ms` and `global_companion_resummon_time_ms` are in Character.ot and in `Stats`, and
`scripts/exe_stat_loads.py` finds no `mov edx` load of either, so the client does not compute the revive time (the server does). The
Reviving popup says 8 seconds, the file 7500 ms: the score uses the file.

The AI files the monster table names for the minions are not in the client's files (`scripts/minion_ai_files.py`: 85 varieties, 40 files, 0 found), and
no stat id of the client holds a skill priority or a use chance. The order in which a minion uses its effects is therefore a model choice.

No table holds the length of an animation. The Fire Djinn's strike lasts its animation, whose last timed event ends at 1733 ms
(`scripts/minion_animation_ends.py` reads it from the monster's .act and .ao files): the score takes that as a lower bound.

The check against Path of Building compares 857 fields of 65 scenarios (weapon attacks, the storm and frost mages' spells, the storm mage's commanded spell, and the
pools of four spectres and three beasts): 787 are equal, 70 are known
differences (the armour and evasion ratios of docs/specs/minions.md, and the rounding of the Energy Shield share, where the client drops the fraction, 0x282ad80;
for the chosen monsters also the resistances: PoB reads the first resistance row of a type, the client's table lists one per element; both read the normal value of a spectre and the rare one of a beast).
