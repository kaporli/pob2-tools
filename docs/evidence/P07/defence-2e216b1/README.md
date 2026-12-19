# PoB 0.26.0 defence evidence (2e216b1)

Computed by PoB 0.26.0 at commit 2e216b1 (tree 1_0), headless through the pob2-mcp engine class:
`Pob2Engine(r'<PoB checkout at 2e216b1>').eval_lua('SCEN_DIR="<this dir>/" return dofile(SCEN_DIR .. "<script>.lua")')`.

| File | Script | Content |
|---|---|---|
| `pob_def_raw.json` | `runner_def.lua` (needs `scenarios_in.json` from `../pob-scenarios-2e216b1/`) | Defence outputs of the 39 end-to-end scenarios (level 50 characters with nodes and items). |
| `pob_def_custom.json` | `custom_def.lua` | 12 defence-heavy cases (Witch level 1 with PoB custom modifiers) against enemy None and Pinnacle. |
| `class_stats.json` | `class_stats.lua` | Naked characters of every class at levels 1, 30, 60, 90 and 100. |

Checks: `python scripts/check_incoming.py --raw docs/evidence/P07/defence-2e216b1/pob_def_raw.json --custom docs/evidence/P07/defence-2e216b1/pob_def_custom.json --pob-src <PoB checkout>/src` (all 63 rows match), and `scripts/check_class_base.py --class-stats docs/evidence/P07/defence-2e216b1/class_stats.json` (see `docs/specs/class-base.md`).
