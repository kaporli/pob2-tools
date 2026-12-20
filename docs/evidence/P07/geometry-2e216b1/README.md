# Scenario geometry (#82): evidence

Steam build 27491293, PoB 0.26.0 (`runs/p12-dev`) as the oracle only. Spec: `docs/specs/scenario-geometry.md`.
Run from the repository root.

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
$D = 'docs/evidence/P07/geometry-2e216b1'
python -m pob2opt.catalog.skill_geometry --install $game --tools $tools --out $D/skill_geometry.json
python scripts/check_skill_geometry.py $D/skill_geometry.json --calc-limit 1000 --out $D/oracle.json
python -m pytest tests/unit/test_scenario_geometry.py -q
```

| File | Content |
|---|---|
| `skill_geometry.json` | The snapshot, 921 effects, hash `97f02ee3c1c2d55c780be56d7eb27b996ee8aab769aa3e9f1690f3bed6912076` (printed by the first command). |
| `oracle.json` | PoB comparison. |

`check_skill_geometry.py` runs PoB live (headless engine from `~/PycharmProjects/pob2-mcp`, data in `runs/p12-dev`); it is not part of the test suite.
442 of the 921 effects have no oracle: they are not in PoB's skill data.

Oracle result: static, 479 effects present in both, 478 equal, 0 different, 1 where PoB has no constant stats (`MPSAzmeriPictStaffProj2`,
`number_of_additional_projectiles` 2 in the client). Calc, 49 one-gem builds at gem level 1 with no modifiers: PoB `AreaOfEffectRadius` equals
the client radius for 49 of 49 and `AreaOfEffectRadiusMetres` equals radius / 10 for 49 of 49 (unit check). Skipped: 213 effects with no radius in
the output (not area skills in PoB's main skill), 5 whose PoB main skill is another effect of the gem. The tests use synthetic fixtures and need no client or PoB.
