# PoB 0.26.0 defence evidence (2e216b1)

Computed by PoB 0.26.0 at commit 2e216b1 (tree 1_0), headless through the pob2-mcp engine class:
`Pob2Engine(r'<PoB checkout at 2e216b1>').eval_lua('SCEN_DIR="<this dir>/" return dofile(SCEN_DIR .. "<script>.lua")')`.

| File | Script | Content |
|---|---|---|
| `pob_def_raw.json` | `runner_def.lua` (needs `scenarios_in.json` from `../pob-scenarios-2e216b1/`) | Defence outputs of the 39 end-to-end scenarios (level 50 characters with nodes and items). |
| `pob_def_custom.json` | `custom_def.lua` | 12 defence-heavy cases (Witch level 1 with PoB custom modifiers) against enemy None and Pinnacle. |
| `pob_def_items.json` | `runner_def_items.lua` with `scenarios_def_in.json` (built by `gen_def_inputs.py`; run with `run_items.py <PoB checkout> <this dir>`) | 48 scenarios with real defence items and nodes: global life, mana, ES, armour, evasion, resistances (under, at and over cap, negative), maximum resistances, defence nodes, and 8 armour-piece cases with local defence mods. |
| `class_stats.json` | `class_stats.lua` | Naked characters of every class at levels 1, 30, 60, 90 and 100. |

Checks (`$game` and `$tools` as in the specs; repo root; hashes for build 27491293):

    python scripts/check_incoming.py --raw docs/evidence/P07/defence-2e216b1/pob_def_raw.json --custom docs/evidence/P07/defence-2e216b1/pob_def_custom.json --pob-src <PoB checkout>/src --install $game --tools $tools --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b
    python scripts/check_class_base.py --install $game --tools $tools --class-base-hash 01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf --class-stats docs/evidence/P07/defence-2e216b1/class_stats.json

`check_incoming` should match all 63 rows (not run in the #259 worktree: no PoB checkout; its arguments were checked). `check_class_base` prints
`27491293 12 classes, 50 naked rows` (see `docs/specs/class-base.md`).

Character defences, 48 scenarios with real defence items and nodes (#252, #256). Expected: 48 ok, records `462c994a1447808c76e77ae7f50f16a69c3a829fce3c3932de17ed534532e8e2`:

    python scripts/check_defences.py --install $game --tools $tools --class-base-hash 01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe --armour-hash 1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-stats docs/evidence/P07/defence-2e216b1/class_stats.json --pob-defences docs/evidence/P07/defence-2e216b1/pob_def_items.json --scenarios docs/evidence/P07/defence-2e216b1/scenarios_def_in.json

The 39 end-to-end scenarios (`pob_def_raw.json` with `../pob-scenarios-2e216b1/scenarios_in.json`): 39 ok, records `d6f2bea7a405eaa4e23c000016e8ac276935a2cd0dbbc8c7435e29a50597fda1`:

    python scripts/check_defences.py --install $game --tools $tools --class-base-hash 01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe --armour-hash 1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-stats docs/evidence/P07/defence-2e216b1/class_stats.json --pob-defences docs/evidence/P07/defence-2e216b1/pob_def_raw.json --scenarios docs/evidence/P07/pob-scenarios-2e216b1/scenarios_in.json

Without `--armour-hash` (#256) the 8 `local_*` scenarios were allowed; with it nothing is allowed. Both counts and digests are the same before and after the
passive rows moved to the client lexicon (#259): the rows of the stats these scenarios carry are equal, and the new rows (conditional, weapon-class, scaled,
MORE) are listed; MORE rows of the pools and attributes are summed, the others are not applied.
