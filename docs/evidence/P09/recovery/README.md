# Recovery and avoidance in the survival timeline (#286): evidence

Steam build 27491293, PoB 0.26.0 at 2e216b1 as the oracle (dev only, never read by the engine). Spec: `docs/specs/scenario-geometry.md` (Recovery and avoidance), `docs/specs/client-constants.md`
(Recovery constants). Code: `pob2opt/combat/recovery_model.py`, `combat/survival_run.py`, `catalog/client_constants.py`. Commands run from the repository root:

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
$E = 'docs/evidence/P07'; $D = 'docs/evidence/P09/recovery'
```

`$H` and `$K` are the hash lines of `docs/evidence/P07/keystones-2e216b1/README.md`.

| File | Content |
|---|---|
| `oracle.txt`, `oracle-rows.json` | PoB comparison, 78 variants (status lines and the compared fields) |
| `pob_recovery.json` | The variants and PoB's results (`Life`, `EnergyShield`, `LifeRegen`, `EnergyShieldRecharge`, `EnergyShieldRechargeDelay`), so the comparison replays without PoB |

## Constants

```powershell
python -m pob2opt.catalog.client_constants --install $game --tools $tools
python -m pob2opt.catalog.client_constants --install $game --tools $tools --recovery
```

The first prints `6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b` (unchanged). The second (schema `/2`) prints `1d02804d9588605fc1d662c4f7d14a503f5fc46115097f1824218975d6095dc2`.
From the client: Character.ot `energy_shield_recharge_rate_per_minute_%` 750 (12.5% of maximum a second), GameConstants `BaseShieldRegenCooldownTimeMs` 4000. Character.ot has no Life regeneration stat.

## PoB comparison

```powershell
python scripts/check_recovery_pob.py --install $game --tools $tools $H $K `
  --recovery-constants-hash 1d02804d9588605fc1d662c4f7d14a503f5fc46115097f1824218975d6095dc2 `
  --set pob $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json `
  --set lexicon $E/lexicon-2e216b1/pob_lex_hits.json $E/lexicon-2e216b1/pob_lex_def.json `
  --inputs pob $E/pob-scenarios-2e216b1/scenarios_in.json --inputs lexicon $E/lexicon-2e216b1/scenarios_lex_in.json `
  --pob-results $D/pob_recovery.json --json $D/oracle-rows.json
```

Replays the saved PoB side: exit 0 and `{'ok': 78}`. To rerun PoB (pob2-mcp engine class, PoB 0.26.0 at 2e216b1; not the pob2 MCP server) replace the last two arguments by
`--pob-root <checkout> --save-pob $D/pob_recovery.json`. `scripts/pob_keystone_runner.lua` keeps `LifeRegen`, `EnergyShieldRecharge` and `EnergyShieldRechargeDelay` in its outputs.

7 scenarios, each without nodes and with passive nodes 1499 and 11580 (+10%, +25% Life Regeneration rate), 4665 (0.2% of maximum Life per second), 15374 (+15% Life Recovery rate), 17973 (+12% recharge rate,
12% faster start), 27686 (+20% recharge rate) and 46091 (-1 second to the base delay), alone and in three combinations. Compared: LifeRegen and EnergyShieldRecharge exactly, the delay to 1e-9.
Result: 78 ok, 0 mismatch; 21 rows with Life regeneration above 0, 42 with a recharge rate above 0, delays 4, 3.5714, 3 and 2.6786 s. Baseline delay 4 s and rate 12.5% a second equal PoB's.

Exceptions, kept in the script with their cause:
* Node 17973 is switchable: a Witch gets the "Living Death" option instead, PoB applies it (its values equal the baseline) and the engine's passive reader does not. The two Witch scenarios
  (`lexicon/def_es_evasion_armour` and its `+body` copy) leave the variants holding node 17973 out (6 variants).
* Node 46091 also holds "40% more recharge rate while on Low Energy Shield": the engine leaves it out without the condition, as PoB does (`left out` notes in `oracle.txt`).
* Not covered (no scenario holds the stat): flat Life regeneration (`base_life_regeneration_rate_per_minute`, item only) and the faster start of gear (`energy_shield_delay_-%`). Both have unit tests.

## Evasion

PoB has no timeline. The saved survival rows (`docs/evidence/P09/survival-run/oracle.json`) with an evade chance check the expected-value timeline: it kills the build in ceil(`TotalNumberOfHits`) hits on
all 13 rows (rows batched by PoB excluded), `evasion_20k_None` (5% crit) at 62. The incoming crit chance uses the same crit confirmation as typed-hit/3: a landed hit crits with chance c x (1 - e) (`test_incoming_crit_is_confirmed_against_evade`). Replay: `tests/unit/test_recovery_model.py::test_pob_total_hits_replay_with_expected_evasion`.

## Tests

```powershell
python -m pytest tests -q
```

`tests/unit/test_recovery_model.py` (constants `/2`, the model, the timeline, both replays). Python 3.12 and 3.10: 5770 passed, 185 skipped, 1 xfailed; the geometry golden
(`tests/unit/geometry_golden.json`) and `tests/unit/test_pob_free_inventory.py` are in that run and unchanged.
