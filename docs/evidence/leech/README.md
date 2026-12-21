# Leech, regeneration and recovery (#354)

Spec: `docs/specs/leech.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data), run through `Pob2Engine`
on `runs/p12-dev`, not the MCP server.

| File | What |
|---|---|
| `pob-results.json` | PoB's leech, hit, instance, on hit, regeneration and recharge outputs, and its per-type hit and crit averages, for 28 variants (Fireball level 20 with added physical damage, Mace Strike level 20 with a mace), enemy level 82 unless the row says otherwise |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_leech_pob.py`): 21 of 28 agree to 1e-6 relative; 7 differ by a rule the client does not state (`differs` gives the reason) |

```
python -m pob2opt.catalog.leech --install <PoE2 Steam dir> --tools <client tools> --out leech.json
python scripts/check_leech_pob.py --snapshot leech.json --pob-results docs/evidence/leech/pob-results.json --json docs/evidence/leech/oracle-rows.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <absolute file>` (the script restarts the engine
every 12 builds).

Rows that differ: five attack rows and one mana row have 1.19 leech instances at once (PoB takes the strongest roll of the instances, the engine the average hit), and
`spell_leech_damage_cap` (PoB caps the lowest and the highest roll apart, where the type ratios differ, 0.005 percent). PoB rounds Life, Mana and Energy Shield per
second to 0.1; the comparison rounds the engine value the same way.

## Snapshot digest (identical on Python 3.10 and 3.12)

| Snapshot | SHA-256 |
|---|---|
| `catalog.leech/1` (57 stat ids, 2 constants, 7 popups, Character.ot recovery rates, two monster Leech Resistance tables) | `75f6f87fa897cd884b74072d86afdb259ef4e2f6468e095d5787b1ecfb9ceaaf` |

## Coverage

`docs/evidence/COVERAGE-MAP/` is regenerated; see the README there.
