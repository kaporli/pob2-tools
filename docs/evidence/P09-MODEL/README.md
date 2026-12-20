# Model-tier workloads (#132, #89): evidence

Spec: `docs/specs/workloads.md`. Steam build 27491293. Run from the repository root.

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = "$env:LOCALAPPDATA\pob2-chayula-audit\client-v1"
python -m pob2opt.catalog.monster_stats --install $game --tools $tools --out docs/evidence/P09-MODEL/monster_stats.json
python -m pob2opt.evaluation.workloads --write benchmarks/p09-model-v1/workloads.json
python scripts/p09_model_workloads.py docs/evidence/P09-MODEL/strong-results.json
python -m pytest tests/unit/test_workloads.py -q
```

| File | Content | SHA-256 of the file |
|---|---|---|
| `monster_stats.json` | `catalog.monster_stats/1` capture, content hash `896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723` (printed by the first command; the same pin as the client score evidence) | `3e2787929562e72580e54fff82f412b2d591192ed5179a2731757aec517174da` |
| `benchmarks/p09-model-v1/workloads.json` | the four definitions, per-workload hashes, set hash `1c82960f963c6f26070e8900feb92b444e3c6075f89044e9eec3b53a8fc5d7f9` | `0ef8fc3632aefb21d5e4c3f26a2579f99e2550aa73093c31793c50f63e30906a` |
| `strong-results.json` | result and sensitivity rows of the invented `STRONG` build (`tests/workload_fixtures.py`) on each workload | `2a4a999f127dd3a759c271a3c70402e06e34b8b056f8633261654454b3614b42` |

`STRONG` is a software fixture, not a scored build and not game data. The tests rerun it and compare with `strong-results.json`. The scored-build end-to-end test uses the
`client_score` test fixtures. No file here is a recording, an Observation or a measured time; every result is tier G3M and `gameplay_validated` is false.
The tests need neither the client nor Path of Building. Only the first command needs the client install.
