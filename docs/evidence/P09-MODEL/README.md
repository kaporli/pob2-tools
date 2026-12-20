# Model-tier workloads (#132, #89): evidence

Spec: `docs/specs/workloads.md`. Steam build 27491293. Run from the repository root.

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
python -m pob2opt.catalog.monster_stats --install $game --tools $tools --out docs/evidence/P09-MODEL/monster_stats.json
python -m pob2opt.catalog.monster_varieties --install $game --tools $tools --out docs/evidence/P09-MODEL/monster_varieties.json
python -m pob2opt.evaluation.workloads --write benchmarks/p09-model-v1/workloads.json
python scripts/p09_model_workloads.py docs/evidence/P09-MODEL/strong-results.json
python -m pytest tests/unit/test_workloads.py -q
```

| File | Content | SHA-256 of the file |
|---|---|---|
| `monster_stats.json` | `catalog.monster_stats/1` capture, content hash `896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723` (printed by the first command; the same pin as the client score evidence) | `3e2787929562e72580e54fff82f412b2d591192ed5179a2731757aec517174da` |
| `monster_varieties.json` | `catalog.monster_varieties/1` capture (3465 varieties, 1926 types, 24 resistance rows), content hash `ae7841af90ab7acdd62e219e9a2e30a3581e2f418ba305bf7f300541ce8b229d` | `a53de98e2e46a28f54871545212e13f4c77bc6640f08db9912232a84a736e7b4` |
| `benchmarks/p09-model-v1/workloads.json` | the four definitions, per-workload hashes, set hash `fd80e0b081f0da3240d91685410becadb3c5cb76a4bc08360feeb77b2283e347` | `1ddc13260ee23fbe0ba4ccfcdd578cb2132961d535dea2107fed6078655a34aa` |
| `strong-results.json` | result and sensitivity rows of the invented `STRONG` (clears) and `MID` (bosses) builds (`tests/workload_fixtures.py`) | `98a6fc6cd3dd7e1c5c46cdf01fd0830ac289e665ab319fa93c1b86a121262003` |

`STRONG` and `MID` are software fixtures, not a scored build and not game data. The tests rerun it and compare with `strong-results.json`. The scored-build end-to-end test uses the
`client_score` test fixtures. No file here is a recording, an Observation or a measured time; every result is tier G3M and `gameplay_validated` is false.
The tests need neither the client nor Path of Building. Only the first command needs the client install.
