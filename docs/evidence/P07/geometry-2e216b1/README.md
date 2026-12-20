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

## Third PR: schema /3

Capture and oracle for `catalog.skill_geometry/3` (spec section "Client data, third PR"). The `/2` files above are unchanged and still load.

```powershell
python -m pob2opt.catalog.skill_geometry --install $game --tools $tools --schema 3 --out $D/skill_geometry_3.json
python scripts/check_skill_geometry.py $D/skill_geometry_3.json --calc-limit 1000 --out $D/oracle_3.json
python -m pytest tests/unit/test_geometry_paths.py -q
```

| File | Content |
|---|---|
| `skill_geometry_3.json` | 1391 effects, hash `d0eb5a9b77e971a73fab339e9dba00557aa23b78a16fc6fc59419c391a40319d`. Part 1 equals the `/2` values on every stat `/2` tracked (checked in the tests). |
| `oracle_3.json` | PoB comparison for `/3`. |

Oracle result (PoB 0.26.0 as oracle only):

* Static, part 1 with the added stats: 505 effects present in both, 504 equal, 0 different, 1 where PoB has no constant stats (as in `/2`). Calc radius and unit: 49 of 49.
* Static, additional stat sets: 185 parts compared, constants and levels both ways (a PoB level value of 0 counts as unlisted). 156 equal. 24 equal once PoB's copy of the primary set's stats is allowed (its export repeats them in later sets; the snapshot keeps each set's own rows).
  2 match a set listed at another index in PoB. 3 are known allowances with their cause in `PART_ALLOWED` (`SunderPlayer`, `AcidicConcoctionPlayer`, `BlazingVortexPlayer`, all part 2), 0 other mismatches, so the run passes its gate. 7 parts PoB lacks.
  For parts that lack a count the primary has, PoB's set repeats it in 9 and not in 7 (`counts_repeated_by_pob`, `counts_not_repeated_by_pob`): the engine refuses contact use of such a part unless `inherit_counts=True` is declared.
* Secondary and tertiary radius scaling under area modifiers has no oracle row (PoB's output was read for the primary radius only).
* Area modifiers: 18 skills with a radius and no stat of their own for it, 5 modifier combinations each (increased, more, several of both, reduced): PoB `AreaOfEffectRadius` equals
  `geometry_model.scale_radius` for 90 of 90. 42 skills or combinations skipped (not the main skill of the gem, or no radius output). The rule (square root of the multiplier truncated to hundredths) was fitted to this
  output: plain `floor(radius * sqrt(multiplier))` disagreed on 3 of 20 first values, so it is a model choice matched to the reference, not client data.
* Chain and fork counts with Chain, Fork and Multishot supports: 15 of 15 equal (PoB `ChainMax`, `ForkCountMax`) on skills PoB treats as chaining with the support applied. 80 combinations are not
  counted by PoB for the skill and 30 were not computed. PoB caps forks at 1 or 2 by its own rule; the client files read here state no cap. Pierce is not compared.
* No PoB output exists for chain range, the fork range, the pierce half width, projectile paths, or the secondary and tertiary radius under area modifiers: those stay model choices or declared inputs in the spec.
