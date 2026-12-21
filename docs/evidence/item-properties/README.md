# Item properties (#352)

Spec: `docs/specs/item-properties.md`. Steam build 27491293. Oracle: PoB 0.26.0 at 2e216b1 (test oracle only, never engine data).

| File | What |
|---|---|
| `pob-results.json` | PoB's item requirements for 8 variants, Life per socket filled (0, 1, 2 runes), Chaos Resistance per corrupted item (1, 2, 3), attack speed increase and critical chance of an alternate-quality bow (quality 0, 5, 20) |
| `oracle-rows.json` | the engine rows beside them (`scripts/check_item_properties_pob.py`): 17 of 17 agree |
| `real-score.json` | `scripts/check_item_properties_score.py`: the opt-in score on the real client snapshots (a level 90 Witch, Arc, enemy level 82), each case with and without the item properties: an unmet Strength requirement (refused), the same with the unique's no-requirements mod (scored), Life per socket filled (0, 1, 2 runes), Life per corrupted item (0, 1, 2), the no-corrupted-item condition, an alternate-quality bow |

```
python -m pob2opt.catalog.item_properties --install <PoE2 Steam dir> --tools <client tools> --out itemprops.json
python -m pob2opt.catalog.socketables --install <PoE2 Steam dir> --tools <client tools> --out socketables.json
python scripts/check_item_properties_pob.py --snapshot itemprops.json --socketables socketables.json \
  --pob-results docs/evidence/item-properties/pob-results.json --json <absolute path>/oracle-rows.json
python scripts/check_item_properties_score.py --install <PoE2 Steam dir> --tools <client tools> --snapshot itemprops.json \
  --socketables socketables.json --json docs/evidence/item-properties/real-score.json
```

To rerun PoB replace `--pob-results` by `--pob-root <PoB 0.26.0 checkout> --mcp <pob2-mcp checkout> --save-pob <absolute file>` (the `Pob2Engine` class, not the
MCP server; absolute paths, the engine changes the working directory; the script restarts the engine every 12 builds).

## Snapshot digest

| Snapshot | SHA-256 |
|---|---|
| `catalog.item_properties/1` (1788 base requirement rows, drop levels, 93 stat texts) | `4d4b3900dc3b653e115a7d8a93a7cfc205874b824d27dcd835c2f440523eeb58` |

## Coverage

`docs/evidence/COVERAGE-MAP/` is regenerated: overall 28.81 to 29.26 percent (modeled 8316 to 8447); the family "item properties" 27.23 to 49.26 percent
(174 of 639 units to 268 of 544; the regex was narrowed). See the README there.
