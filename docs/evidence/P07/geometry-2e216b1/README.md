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

## Fourth PR: schema /4

Capture and oracle for `catalog.skill_geometry/4` (spec sections "Client data, fourth PR" and "Fourth PR additions"). The `/2` and `/3` files above are unchanged and still load.
Run from the repository root.

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
$D = 'docs/evidence/P07/geometry-2e216b1'
python -m pob2opt.catalog.skill_geometry --install $game --tools $tools --schema 4 --out $D/skill_geometry_4.json
python scripts/check_skill_geometry.py $D/skill_geometry_4.json --calc-limit 1000 --out $D/oracle_4.json
python -m pytest tests/unit/test_geometry_eligibility.py tests/unit/test_geometry_paths.py tests/unit/test_scenario_geometry.py tests/unit/test_survival_run.py -q
```

| File | Content |
|---|---|
| `skill_geometry_4.json` | 1392 effects, hash `e235ab947620371250d93e73fbf23f7069836783d15d52bb88d22852c5918e17` (printed by the first command, identical on a second capture). `/3` plus two support area stats and `skill_types` (types of 9191 active effects, allowed, excluded and added types of 785 supports, 18 effects that cannot be supported). |
| `oracle_4.json` | PoB comparison for `/4`. |

The oracle run takes about 25 minutes (it builds many PoB groups) and needs the pob2-mcp checkout and `runs/p12-dev`. It is not part of the test suite. The tests need neither.

Oracle result (PoB 0.26.0 as oracle only). The `/3` checks repeat unchanged: static 505 of 506 equal (1 where PoB lists no constants), radius and unit 49 of 49, parts 156 equal and 24, 2 and 3 allowed, counts 15 of 15.

* Area modifier rows: 90 of 90 (60 skills). The skills that carry skill-side area stats in this build carry value 0, so this run applied none; the non-zero evidence is the injected check below.
* Eligibility: 792048 pairs of active skill and support, 791712 equal. The engine judges a pair from the skill's own types; PoB's `canGrantedEffectSupportActiveSkill` is the oracle.
  The 336 that differ have two causes and none is unexplained: 219 are on the 5 active skills whose type list in PoB's skill data differs from the client's (`skill_types_differ`; compared by PoB's type numbers, because PoB has several names for one number, such as Damage and Hit; `actives_with_different_types` 5 of 1138, `pairs_on_equal_types` 788568),
  and 117 are item-granted supports on item-granted skills, which PoB refuses by a rule the client files do not state (`item_support`). The client is the authority, so the engine follows it. Causes and counts are in `oracle_4.json` under `eligibility.known`.
* Groups: one skill and up to 6 supports in a real PoB group, PoB's verdict on the final skill types (added types included, any order) against `support_eligibility.verdicts`: 54 of 54 equal, 18 of them with added types and 1 with minion types
  (PoB's minion skill types are passed as the declared `minion_types`). 98 not calculable (hidden support names, another main skill). Two fixed groups (Blade Eruption on Armour Breaker) are in the 54: PoB applies no support there, since Blade Eruption's own added type is on its excluded list, as the engine does.
  The conflicting-supports case of the added-type fixpoint has no further oracle row.
* Own area stats, real supports: the 7 supports that carry an area stat on 8 skills: 37 of 37 radii equal with `supports=` and `own_area=True`; 18 pairs the engine refuses as ineligible and PoB does not apply; 1 pair PoB did not take by name
  (`SupportFerociousRoarPlayer` has no gem name to socket by).
* Own area stats, injected: no player skill has a non-zero skill-side area stat, so the final radius percent (+20, -30), the flat radius (+5), more (+25), increased (+40) and all four together were written into PoB's skill data (restored after each run)
  and into a copy of the snapshot: 48 of 48 radii equal on the same 8 skills.
* Not oracle-checked: the secondary and tertiary radius under own stats, fork angle and depth (no PoB output), the minion types PoB gives to skills other than the sampled one.
