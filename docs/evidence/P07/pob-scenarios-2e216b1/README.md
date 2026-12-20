# PoB scenarios (PoB 0.26.0, commit 2e216b1)

> Digest note (#292): the damage snapshot hash is now `890901cb...` (was `6a14155b...`; the support catalog is v3, read from the client stat text). The commands below use it; the results are unchanged; the typed-hit/4 and typed-hit/5 command lines are retired audits and only historical (the rule label of scored builds reads typed-hit/8 where it read typed-hit/6). See `docs/evidence/P07/supports-client-434e656/README.md`.

39 scenarios computed by Path of Building PoE2 0.26.0 at commit 2e216b1, passive tree 1_0, character level 50.
pob_hits.json is the input to the `--pob-hits` option of `check_typed_v4.py`, `check_typed_v5.py` and `check_typed_v6.py`.

Files:

* `scenarios_in.json`: scenario definitions (class, skill, nodes, items, supports, enemy).
* `gen_inputs.py`: generates `scenarios_in.json`. `BASE` env var points to a directory with `gear-excerpt/ModItem.lua` and `passive-excerpt/`.
* `runner.lua`: runs the scenarios in the PoB engine, writes `pob_raw.json`. Reads the `SCEN_DIR` global or environment variable.
* `assemble.py`: turns `pob_raw.json` into `pob_hits.json`. Needs `pob_nodes_1_0.json` and `passives.json` in `PASSIVE_DIR` (default `<dir>/passive-excerpt`). These are derived from PoB and client files and are not committed.
* `pob_hits.json`: result.

## Reproduce

Run headless with the pob2-mcp engine class:

```python
from pob2mcp.engine import Pob2Engine
e = Pob2Engine(r'<PoB checkout at 2e216b1>')
e.eval_lua('SCEN_DIR = "<dir>" dofile("<dir>/runner.lua")')
```

Then `python assemble.py <dir>`.

## Runner fixes

* Gems that PoB marks `fromItem` are selected by exact name.
* The field filter keeps Lightning fields. It used to skip names starting with "Light".

## Node substitutions for tree 1_0

Node 375 is replaced by 27144 and node 6554 by 22713.

## Audits

`$game` and `$tools` as in the specs. Repo root, PowerShell.

> Retired (#259 PR 2): the typed-hit/4 audit below (`check_typed_v4.py` as a command) no longer exists with `catalog.gear_mods/1`; its output files stay as the record.

typed-hit/4 (expected: records digest `664076cae151f765262f75be76e490f16e855a5fb2c9fd19deff9045863a60d8` on the first line, the 143 pinned scenarios; a second line `lexicon scenarios 3468 ...` with records digest `6b58dd845e123122b024951d1e5602a0fcfa53bf4eabf29a3c6fae296e8c865a` (`5cfb8bda...` up to c3e1ba4, PR #269; it moved with PR #270, typed-hit/7 conditions: `6b58dd84...` at d536adf, the tip of #270, and at every merge after it, with the same counts: 3468 scenarios, `applied` 91; 3294 and `4bfd2fc7...` before the vocabulary round, #261); 21 ok, 16 allowed, 2 skipped, exit 0):

```powershell
python scripts/check_typed_v4.py --install $game --tools $tools --conversions-hash 612515dd2d6226cfcc9ec61e160d9b921f1d11a5c6f073ebfe7392c2d5170d81 --cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --pob-hits docs/evidence/P07/pob-scenarios-2e216b1/pob_hits.json --allow mace_strike_flat_phys_and_pct,mace_strike_aspd_crit_acc,rolling_slam_ring_added_phys,armour_breaker_amulet_crit,boneshatter_bare,boneshatter_heavy_swing,armour_breaker_enemy_res_armour,bow_shot_aspd_crit,ice_shot_elemental_nodes,rain_of_arrows_ring_amulet,fireball_controlled_destruction,spark_added_lightning_amulet,frostbolt_cold_flat_res_pen,freezing_shards_controlled_destruction,lightning_arrow_phys_lightning,lightning_arrow_conc_area
```

> Retired (#259 PR 2): the typed-hit/5 audit below (`check_typed_v5.py` as a command) no longer exists with `catalog.gear_mods/1`; its first digest line is printed by `check_typed_v6.py`.

typed-hit/5 (expected: 23 ok, 14 allowed, 2 skipped, exit 0, records digest `a12ee642954391e3d1932de870c99282c693598003c0b365123397f7faecfba1`):

```powershell
python scripts/check_typed_v5.py --install $game --tools $tools --conversions-hash 15d773ddae09da0d4245ac9b430d3e4a21d4882236aa35e764badfc95dff2526 --cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --pob-hits docs/evidence/P07/pob-scenarios-2e216b1/pob_hits.json --allow mace_strike_flat_phys_and_pct,mace_strike_aspd_crit_acc,rolling_slam_ring_added_phys,armour_breaker_amulet_crit,boneshatter_bare,boneshatter_heavy_swing,armour_breaker_enemy_res_armour,bow_shot_aspd_crit,ice_shot_elemental_nodes,rain_of_arrows_ring_amulet,fireball_controlled_destruction,spark_added_lightning_amulet,frostbolt_cold_flat_res_pen,freezing_shards_controlled_destruction
```

Under typed-hit/4 the dataset gives 21 of 39 exact. Under typed-hit/5, 23 of 39. Under typed-hit/6, 29 of 39. The scenario audits (records digests) are pinned to the old hand-table stat list; these PoB scenarios run on the full client lexicon (docs/specs/passives.md). The counts and the allow list are unchanged by that.

typed-hit/6 (expected: 29 ok, 8 allowed, 2 skipped, exit 0). Three result lines before the scenarios: the pinned records digest, which equals the typed-hit/5 digest `a12ee642954391e3d1932de870c99282c693598003c0b365123397f7faecfba1` (/6 changes none of those results); `weapon-class scenarios 348 29 stats 11 classes ...` with digest `723790eda91b3da555aa22414e9ea5ae3431df8afae8d24b6a649b77b60bb715`; the gear line (`hand table 97 stats, 58 on items: lexicon reproduces 57 exactly, 1 differ by the Hit tag only`); then the typed-hit/6 digest `1a7ef8f654f0b4a4ce56180c64b19e5db39cc48a3dc05931bee7bec3dd9130c7`. `--gear-hash` is the `catalog.gear_mods/2` snapshot (`python -m pob2opt.catalog.gear --install $game --tools $tools`; since #259 PR 2 it captures `gear_mods/2` by default and `--schema` is gone), which selects the rule; the other hashes are as in typed-hit/5:

```powershell
python scripts/check_typed_v6.py --install $game --tools $tools --conversions-hash 9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4 --cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash 188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8 --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --pob-hits docs/evidence/P07/pob-scenarios-2e216b1/pob_hits.json --allow mace_strike_flat_phys_and_pct,mace_strike_aspd_crit_acc,rolling_slam_ring_added_phys,armour_breaker_amulet_crit,boneshatter_bare,boneshatter_heavy_swing,armour_breaker_enemy_res_armour,rain_of_arrows_ring_amulet
```

## Allowed scenarios (typed-hit/5)

| Scenarios | Cause |
|---|---|
| mace_strike_flat_phys_and_pct, mace_strike_aspd_crit_acc, rolling_slam_ring_added_phys, armour_breaker_amulet_crit, boneshatter_bare, boneshatter_heavy_swing, armour_breaker_enemy_res_armour | Client Morning Star base is newer than PoB's (PoB `mace.lua`: 34 to 51, rate 1.35, Sunder implicit). |
| ice_shot_elemental_nodes | Passive `bow_damage_+%` (node 34612) is refused by the passives table. PoB applies 24% (12% elemental plus 12%), the engine 12%. Conversion itself matches. |
| fireball_controlled_destruction, spark_added_lightning_amulet, frostbolt_cold_flat_res_pen, freezing_shards_controlled_destruction | Gear mods "adds X to Y damage to spells" are refused (#238). |
| bow_shot_aspd_crit | Passive `bow_attack_speed_+%` is refused. |
| rain_of_arrows_ring_amulet | Manual gem gate (#221). |

Two scenarios are skipped (item quality 20, unmodeled).
The two lightning_arrow scenarios are refused under typed-hit/4 (skill conversion, #242) and compared under /5.

## Allowed scenarios (typed-hit/6)

`bow_shot_aspd_crit` and `ice_shot_elemental_nodes` are ok: the passive weapon-class rows (`bow_attack_speed_+%`, `bow_damage_+%`) apply to a Bow attack.
The two lightning_arrow scenarios stay ok.

| Scenarios | Cause |
|---|---|
| mace_strike_flat_phys_and_pct, mace_strike_aspd_crit_acc, rolling_slam_ring_added_phys, armour_breaker_amulet_crit, boneshatter_bare, boneshatter_heavy_swing, armour_breaker_enemy_res_armour | Unchanged: client Morning Star base is newer than PoB's. |
| (fireball_controlled_destruction, spark_added_lightning_amulet, frostbolt_cold_flat_res_pen, freezing_shards_controlled_destruction) | No longer allowed: under typed-hit/6 the hit consumes the flat added names `FireMin`, `FireMax`, ... that the lexicon lists without a consumer (gated on the rule, so /4 and /5 are unchanged). All four equal PoB. |
| rain_of_arrows_ring_amulet | Manual gem gate (#221). |

