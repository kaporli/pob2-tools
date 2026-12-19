# PoB 0.26.0 defence evidence (2e216b1)

Computed by PoB 0.26.0 at commit 2e216b1 (tree 1_0), headless through the pob2-mcp engine class:
`Pob2Engine(r'<PoB checkout at 2e216b1>').eval_lua('SCEN_DIR="<this dir>/" return dofile(SCEN_DIR .. "<script>.lua")')`.

| File | Script | Content |
|---|---|---|
| `pob_def_raw.json` | `runner_def.lua` (needs `scenarios_in.json` from `../pob-scenarios-2e216b1/`) | Defence outputs of the 39 end-to-end scenarios (level 50 characters with nodes and items). |
| `pob_def_custom.json` | `custom_def.lua` | 12 defence-heavy cases (Witch level 1 with PoB custom modifiers) against enemy None and Pinnacle. |
| `pob_def_items.json` | `runner_def_items.lua` with `scenarios_def_in.json` (built by `gen_def_inputs.py`; run with `run_items.py <PoB checkout> <this dir>`) | 48 scenarios with real defence items and nodes: global life, mana, ES, armour, evasion, resistances (under, at and over cap, negative), maximum resistances, defence nodes, and 8 armour-piece cases with local defence mods. |
| `class_stats.json` | `class_stats.lua` | Naked characters of every class at levels 1, 30, 60, 90 and 100. |

Checks: `python scripts/check_incoming.py --raw docs/evidence/P07/defence-2e216b1/pob_def_raw.json --custom docs/evidence/P07/defence-2e216b1/pob_def_custom.json --pob-src <PoB checkout>/src` (all 63 rows match), and `scripts/check_class_base.py --class-stats docs/evidence/P07/defence-2e216b1/class_stats.json` (see `docs/specs/class-base.md`).

Character defences: `python scripts/check_defences.py --install $game --tools $tools --class-base-hash 264c6d97d63a2e66c4d3b7531801dacebead3dd0335b185ac1063d8601a438d2 --passives-hash a2767393b09f2e304ad48bebd9f96868445c2048d8ff505482368c82c17fd9e7 --gear-hash e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe --class-stats docs/evidence/P07/defence-2e216b1/class_stats.json --pob-defences docs/evidence/P07/defence-2e216b1/pob_def_items.json --scenarios docs/evidence/P07/defence-2e216b1/scenarios_def_in.json --allow local_body_evasion,local_body_armour_es_hybrid,local_helmet_armour,local_helmet_es_life,local_shield_armour_evasion,local_body_es_plus_global,local_body_pct_armour,local_body_bare_base_only` gives 40 ok, 8 allowed (item base defences not modeled; only Armour, Evasion and Energy Shield differ), records `45f4ab80e7f4de36f53caf154d1294d3aec89198177c99ebb433b80490fc8c8d`. With `pob_def_raw.json` and `../pob-scenarios-2e216b1/scenarios_in.json` all 39 match.
