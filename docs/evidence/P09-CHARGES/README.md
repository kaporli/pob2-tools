# P09-CHARGES: Flicker Strike under a stated charge assumption (#298)

Spec: `docs/specs/charge-skills.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-oracle.json` | PoB outputs for four plain Flicker Strike builds at 0 to 5 forced Power Charges (`scripts/p09_charge_oracle.py`) |
| `parity.json` | the engine rows beside them (`scripts/check_charge_skills.py`): 24 of 24 ok |

Builds: Wrapped Quarterstaff at character level 90 with Flicker Strike 20 and 10, Gothic Quarterstaff 90 / 20, Crackling Quarterstaff 70 / 20.
No passives, no modifiers, quality 0 (PoB reads a normal item as quality 20; the script sets 0), bare enemy (no armour, evasion or resistance).

## Results

| Quantity | Engine vs oracle |
|---|---|
| Strikes per use (1 + 2 per charge) | equal (1, 3, 5, 7, 9, 11) |
| Strikes per second (use rate x strikes) vs `Speed` | within 0.23 percent (largest deviation 0.00228) |
| Use rate vs `Speed` / strikes | within 0.23 percent |
| Damage of one strike vs `AverageDamage` | within 1 (PoB stores each end of the hit range as an integer; largest difference 0.31) |
| Damage of one use vs `AverageBurstDamage` | within 1 per strike |
| DPS vs `TotalDPS` | within the two tolerances above |

PoB 2e216b1 averages the speed of the additional strikes over the whole use (`Speed` grows with charges: 0.7, 1.232, 1.456, 1.575, 1.652,
1.708 for the Wrapped Quarterstaff) and rounds that bonus to a whole percent. The engine uses the client constants without rounding. The
v1 table `docs/evidence/P09-T01.1/pob-charge-table.json` (ce566ea) shows a constant `Speed`; it predates this behaviour.
PoB's `TotalDPS` is `AverageDamage` x `Speed`, which equals damage per use x use rate, so the engine's `dps` is the same quantity.

## Repeat

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'; $tools = "$env:LOCALAPPDATA/pob2-chayula-audit/client-v1"
python -m pob2opt.catalog.skill_charges --install $game --tools $tools     # 55 effects, e0faffe6fe6e30f8fe1110fac2c464bd354f27601da1e3c634ea00fa09f19c9a
cd <pob2-mcp checkout>; python <repo>/scripts/p09_charge_oracle.py --pob-root <PoB 2e216b1 checkout> --mcp . --out <repo>/docs/evidence/P09-CHARGES/pob-oracle.json
python scripts/check_charge_skills.py --install $game --tools $tools <the snapshot hashes of docs/evidence/P07/score-2e216b1/README.md> `
    --charges-hash e0faffe6fe6e30f8fe1110fac2c464bd354f27601da1e3c634ea00fa09f19c9a --json docs/evidence/P09-CHARGES/parity.json
```

## Digests

Pinned digests are unchanged: the full unit suite passes on 3.12 and 3.10 with no pin edited. `Score.charges` is left out of `as_dict` when None
and `workloads.BuildInputs` is not changed (a charge build is `ChargedBuildInputs`), so the P09 suite hash and every score digest are the same.

## Limits

Single-target reading (all strikes hit the cast target). Charges are the caller's count, all consumed per use. Charged Staff, generation,
expiry and the build's maximum are not modelled. Builds with item modifiers are not in the oracle set (the hit model is checked
by `docs/evidence/P07/score-2e216b1/`). A workload result under a charge method is a model-tier reading, not a `p09-flicker-v2` result.
