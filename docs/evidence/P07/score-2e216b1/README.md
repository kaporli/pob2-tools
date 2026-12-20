# Whole-build client score (#267): evidence

> Digest note (#292): the support catalog is v3 (rows read from the client stat text) and the damage snapshot hash is `890901cb...` (was `6a14155b...`, the v2 hand table). The commands below use the new hash. Every smoke `scores_digest` moved by that pin and by the rule id of scored builds (typed-hit/6 is typed-hit/8), and so did the `ranking_digest` of scorable pools (it embeds the per-score digests): the `smoke-*.json` files carry the new values, every other field equal to a rerun. Old and new values: `docs/evidence/P07/supports-client-434e656/README.md`.

> Digest note (#259 PR 2): the `catalog.skill_conversions/2` hash is now `9011172d...` (was `15d773dd...`: refusal wording only), and the smoke `scores_digest` (and, where candidates are ranked, the `ranking_digest`) embeds that pin. The values below are the reruns of these commands on the new hash: `615cca95...` to `9e5585d3...`. Scores, rankings and coverage are unchanged (`docs/evidence/P07/pob-free-2-8782e4d/README.md`).

Base 32bb423, Steam build 27491293, PoB 0.26.0 at 2e216b1 as the oracle. Spec: `docs/specs/client-score.md`. All commands run from the
repository root with `PYTHONPATH` set to `pob2-optimizer` and `scripts` (the scripts import each other by bare name):

```powershell
$env:PYTHONPATH = "$PWD\pob2-optimizer;$PWD\scripts"
$game = 'C:/Program Files (x86)/Steam/steamapps/common/Path of Exile 2'
$tools = 'C:\Users\Elias\AppData\Local\pob2-chayula-audit\client-v1'
$E = 'docs/evidence/P07'; $D = "$E/score-2e216b1"
$H = '--cost-hash 449818cefcbd473b2c59d11bfa110c4af74493e074462e6486812f6a6a5c79d3 --timing-hash d5b9648eb2148c2d5ecf9b455fe4a9f79ec67da413bcd4429b5260136f01b895 --profile-hash 28f6885316bd90f7a37cedb396c44c47c6c057654950bef09e5f0255bb7efb77 --passives-hash ae8a3f68bbc3e1efcede19f0215a233798367e9ac3d369afcfb6c03df3746e3a --gear-hash 188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8 --conversions-hash 9011172d1174756786dd947b866c458e3778b5008fb43b830fba6c6b431bbbc4 --constants-hash 6eb8b1b7eb8c021a0fcf364441acbaf9d9274976a96a07da3cf2653ddad6ea5b --class-base-hash 01f0657d11f7ebf2140c910f52878de415a4b5ff0d8cca92c041a7aaf318b0cf --armour-hash 1b9e2eb9d2b44eb21ca3f4ea8ad4d5d9d4f2b039e932baa1e2f52f0d51f6155b --monsters-hash 896307cbabff01851c876ebff0f7f535841f89dc0cf50301e47e99c0d6e4e723'
$V2 = '--damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f'   # support catalog v3 (typed-hit/8), moved in #292
$V3 = '--damage-hash 890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f'   # support catalog v3 (typed-hit/8), the same snapshot as $V2 since #292
$SETS = "--set pob $E/pob-scenarios-2e216b1/pob_hits.json $E/defence-2e216b1/pob_def_raw.json --set lexicon $E/lexicon-2e216b1/pob_lex_hits.json $E/lexicon-2e216b1/pob_lex_def.json"
```

New hash: monster stats `catalog.monster_stats/1` `896307cb...` (`python -m pob2opt.catalog.monster_stats --install $game --tools $tools`).
Every other hash is the one of the earlier P07 READMEs. Each client run captures the snapshots first (about 75 s).

| File | Content |
|---|---|
| `parity.txt`, `parity-rows.json` | Whole-build parity, support catalog v2 (typed-hit/6): output, records digest, rows |
| `parity-v3.txt`, `parity-v3-rows.json` | The same on catalog v3 (typed-hit/8) |
| `parity-rewards-none.txt`, `parity-rewards-all.txt` (and `-rows.json`) | The rewards experiment: no rewards, and the client preset |
| `smoke-{uniform,readable,scorable}.json` | Smoke search, Python 3.12; `-py310` the same on 3.10; `smoke-scorable-second-run.json` a second 3.12 invocation |
| `supports-ceiling.txt`, `supports-ceiling.json` | Supports ceiling, with every support's classification |
| `audit-conditions-typed-hit-7.txt`, `audit-typed-hit-6.txt` | The unchanged-digest checks of the earlier rules |

## 1. Whole-build parity (39 hit scenarios and 31 lexicon scenarios)

```powershell
python scripts/check_client_score.py --install $game --tools $tools $H $V2 $SETS --enemy-check --json $D/parity-rows.json
```

Expected: exit 0, `{'ok': 37, 'allowed:unmapped': 13, 'allowed:refused': 10, 'allowed:skipped': 2, 'allowed:mismatch': 8}`, records
`cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5`, `TotalEHP equal to 1e-9 on 42 scenarios`,
`ranked (coverage at least the threshold): 29 of 45 scored`, `enemy check: 50 scenarios equal, 2 differ`.
The same with `$V3 --supports v3` gives the same counts and records, and 28 of 45 ranked. The one scenario that changes is `pob/lightning_arrow_conc_area`: coverage 1.0 on v2 and 0.0 on v3 (hit and
TotalDPS are equal). The Concentrated Effect support's Area-scoped damage row, `support:SupportConcentratedAreaPlayer` `Damage`, is judged `scope: needs Area` by
the hit (Lightning Arrow is not an area hit) and listed as unapplied, so it is a coverage unit; v2 skipped it without a trace and never counted it. Coverage is not
comparable between the two catalogs for builds with supports.

Each scenario is mapped as in `check_typed_v4` (`build_scenario`), scored as a whole build with PoB's nine default campaign rewards and the
scenario's own enemy armour, evasion and resistances, and compared on: the audited per-end fields (crit chance and multiplier, speed, per-type
hit ends), hit chance from the computed accuracy (class, level, Dexterity), `AverageHit`, `AverageDamage`, `Speed`, `TotalDPS`, and `TotalEHP`
(1e-9 relative). PoB's enemy hit is oracle configuration in the script (level damage x 1.5 / 4.40, chaos / 2.5, 5% crit, 700 ms): the client
monster table gives the level's damage, accuracy, armour and evasion. A scenario with a boss tier is refused (no client preset). DPS and
`AverageHit` have to be within the bound that PoB's integer hit ends (each end 1/2) and its two-place speed give. Inside that bound the
relative error can still be large for small hits (`freezing_shards_nodes_weapon` -8.0%, hit ends of about 5): the bound is not a tolerance on the
percentage. Median relative DPS error of the 37 ok rows: 0.76%.

By set: the 39 hit scenarios 27 ok, 7 unmapped (Morning Star), 3 refused (two boss tier, `rain_of_arrows_ring_amulet`), 2 skipped (quality 20).
The 31 lexicon scenarios 10 ok, 8 mismatch, 7 refused, 6 unmapped. `TotalEHP` of the 37 ok rows equals PoB's to 1e-12 relative (the score rounds to 12 digits).

The known Morning Star (7) and quality (2) cases stay allowed. The other causes are those of the typed-hit/6 READMEs (`lexicon-2e216b1/README.md`, causes of the
17 allowed) and, for the build-side mismatches, the engine's own unapplied and refused lists (printed under each row in `parity.txt`).

### Rewards

```powershell
python scripts/check_client_score.py ... $V2 $SETS --rewards none   # parity-rewards-none.txt
python scripts/check_client_score.py ... $V2 $SETS --rewards all    # parity-rewards-all.txt
```

With PoB's nine default rewards `TotalEHP` equals PoB's on 42 scenarios. With no rewards (exit 1) and with the client preset (exit 1; it adds
`static:FinnPotionUsed`, +10 Life) it equals PoB's on none: 37 scenarios mismatch. PoB's runner had its nine defaults on. The engine default stays the client
preset; the parity passes PoB's set. Hit chance is the same in all three runs: no default reward carries Dexterity, so the PoB parity does not exercise the
accuracy path (`HitRequest.rewards`). `tests/unit/test_client_score.py::test_reward_dexterity_reaches_the_base_accuracy` does.

### Enemy

`--enemy-check`: the client's natural armour and evasion equal PoB's enemy in 50 scenarios (levels 30 to 89). The 2 that differ are the boss-tier
scenarios at level 82 (PoB armour 8063, evasion 1175; client natural 5375, 941). I did not read PoB's monster tables (outside this task's access):
the damage and accuracy tables are shown equal by use. `TotalEHP` is equal to 1e-9 at enemy levels 35, 41, 45, 47, 50, 53, 55, 60, 77, 83 and 85.

### Per scenario

Columns: PoB `TotalDPS` / engine (relative), `TotalEHP` relative difference, coverage, ranked at the 0.9 threshold, cause of a non-ok status.

| Scenario | Status | TotalDPS PoB / engine | EHP | Coverage | Ranked | Cause |
|---|---|---|---|---|---|---|
| pob/mace_strike_bare_club | ok | 25.88 / 25.69 (-0.76%) | -8.2e-13 | 1.000 | yes |  |
| pob/mace_strike_phys_pct | ok | 43.39 / 43.35 (-0.10%) | -8.2e-13 | 1.000 | yes |  |
| pob/mace_strike_flat_phys_and_pct | allowed unmapped | - | - | - | - | client Morning Star base is newer than PoB's (34 to 51 at 1.35, Sunder implicit) |
| pob/mace_strike_aspd_crit_acc | allowed unmapped | - | - | - | - | client Morning Star base is newer than PoB's (34 to 51 at 1.35, Sunder implicit) |
| pob/armour_breaker_flat_fire_nodes | ok | 13.76 / 14.09 (+2.46%) | -8.2e-13 | 1.000 | yes |  |
| pob/rolling_slam_ring_added_phys | allowed unmapped | - | - | - | - | client Morning Star base is newer than PoB's (34 to 51 at 1.35, Sunder implicit) |
| pob/armour_breaker_amulet_crit | allowed unmapped | - | - | - | - | client Morning Star base is newer than PoB's (34 to 51 at 1.35, Sunder implicit) |
| pob/rolling_slam_acc_nodes_boss_default | allowed refused | - | - | - | - | PoB boss tier (default Boss config): no client preset |
| pob/boneshatter_bare | allowed unmapped | - | - | - | - | client Morning Star base is newer than PoB's (34 to 51 at 1.35, Sunder implicit) |
| pob/boneshatter_phys_aspd | ok | 15.28 / 15.15 (-0.88%) | -8.2e-13 | 1.000 | yes |  |
| pob/boneshatter_heavy_swing | allowed unmapped | - | - | - | - | client Morning Star base is newer than PoB's (34 to 51 at 1.35, Sunder implicit) |
| pob/armour_breaker_enemy_res_armour | allowed unmapped | - | - | - | - | client Morning Star base is newer than PoB's (34 to 51 at 1.35, Sunder implicit) |
| pob/bow_shot_bare | ok | 29.53 / 29.08 (-1.53%) | -1.0e-13 | 1.000 | yes |  |
| pob/bow_shot_phys_flat | ok | 70.56 / 70.22 (-0.49%) | -1.0e-13 | 1.000 | yes |  |
| pob/bow_shot_aspd_crit | ok | 15.85 / 15.86 (+0.06%) | -1.0e-13 | 1.000 | yes |  |
| pob/ice_shot_elemental_nodes | ok | 33.08 / 33.69 (+1.85%) | -1.0e-13 | 1.000 | yes |  |
| pob/rain_of_arrows_ring_amulet | allowed refused | - | - | - | - | manual gem gate (#221) |
| pob/lightning_arrow_phys_lightning | ok | 34.71 / 34.49 (-0.63%) | -1.0e-13 | 1.000 | yes |  |
| pob/lightning_arrow_conc_area | ok | 15.94 / 15.95 (+0.08%) | -1.0e-13 | 1.000 | yes |  |
| pob/tornado_shot_deadly_poison_pct_acc | ok | 1.281 / 1.305 (+1.83%) | -1.0e-13 | 1.000 | yes |  |
| pob/fireball_bare | ok | 9.808 / 9.808 (+0.00%) | -1.0e-13 | 1.000 | yes |  |
| pob/fireball_fire_nodes | ok | 12.04 / 12.16 (+1.04%) | -1.0e-13 | 1.000 | yes |  |
| pob/fireball_spell_dmg_weapon | ok | 19.62 / 19.81 (+1.00%) | -1.0e-13 | 1.000 | yes |  |
| pob/fireball_controlled_destruction | ok | 31.25 / 30.94 (-0.99%) | -1.0e-13 | 1.000 | yes |  |
| pob/firebolt_crit_nodes | ok | 13.92 / 13.66 (-1.86%) | -1.0e-13 | 1.000 | yes |  |
| pob/firebolt_cast_speed_ring | ok | 17 / 17.12 (+0.69%) | -1.0e-13 | 1.000 | yes |  |
| pob/firebolt_elemental_focus | ok | 19.8 / 19.76 (-0.19%) | -1.0e-13 | 1.000 | yes |  |
| pob/spark_bare | ok | 8.564 / 8.564 (+0.00%) | -1.0e-13 | 1.000 | yes |  |
| pob/spark_lightning_nodes | ok | 10.9 / 11.3 (+3.71%) | -1.0e-13 | 1.000 | yes |  |
| pob/spark_added_lightning_amulet | ok | 34.71 / 34.79 (+0.23%) | -1.0e-13 | 1.000 | yes |  |
| pob/spark_boss_default | allowed refused | - | - | - | - | PoB boss tier (default Boss config): no client preset |
| pob/arc_cold_fire_mix | ok | 16.8 / 16.78 (-0.09%) | -1.0e-13 | 1.000 | yes |  |
| pob/frostbolt_cold_nodes | ok | 11.54 / 11.44 (-0.88%) | -1.0e-13 | 1.000 | yes |  |
| pob/frostbolt_cold_flat_res_pen | ok | 23.52 / 23.62 (+0.43%) | -1.0e-13 | 1.000 | yes |  |
| pob/freezing_shards_nodes_weapon | ok | 4.808 / 4.424 (-8.00%) | -1.0e-13 | 1.000 | yes |  |
| pob/freezing_shards_controlled_destruction | ok | 14.17 / 14.3 (+0.94%) | -1.0e-13 | 1.000 | yes |  |
| pob/fireball_witch_ring_amulet | ok | 15.73 / 15.72 (-0.06%) | -1.0e-13 | 1.000 | yes |  |
| pob/mace_strike_phys_pct_quality20 | allowed skipped | - | - | - | - | item quality is not modeled |
| pob/bow_shot_phys_flat_quality20 | allowed skipped | - | - | - | - | item quality is not modeled |
| lexicon/sword_one_hand | allowed unmapped | - | - | - | - | weapon base tables differ (Broadsword 9 to 12 at 1.5) |
| lexicon/axe_two_hand | allowed refused | - | - | - | - | skill requirement Any Martial Weapon refused (Guillotine Drop) |
| lexicon/flail_melee | allowed refused | - | - | - | - | skill requirement Any Martial Weapon refused (Guillotine Drop) |
| lexicon/dagger_stab | allowed mismatch | 7.21 / 7.031 (-2.47%) | -7.9e-13 | 0.800 | no | gain_accuracy_rating_equal_to_intelligence (open subject): accuracy |
| lexicon/spear_stab | allowed unmapped | - | - | - | - | weapon base tables differ (Hunting Spear 10 to 17) |
| lexicon/crossbow_shot | allowed refused | - | - | - | - | crossbow attack time is not modeled (requirement gate) |
| lexicon/bow_shot_class | ok | 10.58 / 10.73 (+1.45%) | -1.0e-13 | 0.833 | no |  |
| lexicon/rain_of_arrows_misc | allowed refused | - | - | - | - | manual gem gate (#221) |
| lexicon/quarterstaff_strike | allowed unmapped | - | - | - | - | weapon base tables differ (Wrapped Quarterstaff 7 to 12) |
| lexicon/spell_area_phys | ok | 12.04 / 11.97 (-0.59%) | -1.0e-13 | 0.286 | no |  |
| lexicon/spell_focus_final | allowed mismatch | 11.68 / 9.506 (-18.60%) | +6.2e-13 | 0.083 | no | non-skill gain-as passive rows have no consumer (PoB fire and cold hit ends 0 to 1) |
| lexicon/spell_staff_final | ok | 12.6 / 12.19 (-3.22%) | -7.9e-13 | 0.200 | no |  |
| lexicon/spell_mana_arcane | allowed mismatch | 11.97 / 10.4 (-13.04%) | -9.1e-14 | 0.111 | no | Arcane Surge cast speed (open subject base_should_have_arcane_surge_from_stat) |
| lexicon/def_resists | ok | 5.75 / 5.704 (-0.80%) | +3.9e-13 | 1.000 | yes |  |
| lexicon/def_max_resists | allowed refused | - | - | - | - | build_scenario maps a shield in Weapon 2 to a weapon base (two weapons worn) |
| lexicon/def_life_mana | allowed refused | - | - | - | - | crossbow attack time is not modeled (requirement gate) |
| lexicon/def_es_evasion_armour | allowed mismatch | 10.2 / 10.2 (+0.00%) | -1.1e-02 | 0.923 | yes | evasion_rating_also_reduces_physical_damage (conditional row, 1 of 13): EHP; coverage 0.923 is above the threshold |
| lexicon/def_spirit_misc | allowed unmapped | - | - | - | - | weapon base tables differ (Wrapped Quarterstaff) |
| lexicon/def_immunities | ok | 7.332 / 7.255 (-1.05%) | -3.3e-13 | 0.000 | no |  |
| lexicon/mixed_01 | ok | 6.963 / 7.007 (+0.63%) | +2.9e-13 | 0.000 | no |  |
| lexicon/mixed_02 | ok | 4.683 / 4.725 (+0.91%) | -2.1e-13 | 0.000 | no |  |
| lexicon/mixed_03 | ok | 9.808 / 9.808 (+0.00%) | -4.6e-13 | 0.000 | no |  |
| lexicon/mixed_04 | ok | 9.1 / 9.1 (+0.00%) | -7.3e-13 | 0.000 | no |  |
| lexicon/mixed_05 | allowed unmapped | - | - | - | - | weapon base tables differ (Wrapped Quarterstaff) |
| lexicon/mixed_06 | allowed refused | - | - | - | - | crossbow attack time is not modeled (requirement gate) |
| lexicon/mixed_07 | allowed unmapped | - | - | - | - | weapon base tables differ (Hunting Spear) |
| lexicon/mixed_08 | ok | 10.4 / 10.4 (+0.00%) | -3.6e-13 | 0.000 | no |  |
| lexicon/mixed_09 | allowed mismatch | 20.78 / 6.913 (-66.72%) | -9.8e-14 | 0.000 | no | keystone_avatar_of_fire (open subject): damage conversion not modeled |
| lexicon/mixed_10 | allowed mismatch | 5.908 / 5.851 (-0.96%) | +1.1e+03 | 0.000 | no | keystones (open subjects) change life and damage; coverage below the threshold |
| lexicon/mixed_11 | allowed mismatch | 9.808 / 9.808 (+0.00%) | -2.9e-01 | 0.000 | no | keystones (open subjects) change the defences; coverage below the threshold |
| lexicon/mixed_12 | allowed mismatch | 8.125 / 9.1 (+12.00%) | +1.0e-12 | 0.000 | no | resolute_technique (open subject): crit chance 0; coverage below the threshold |

The threshold: 9 of the 37 ok scenarios are not ranked (coverage below 0.9, six of them at 0: `def_immunities`, `mixed_01` to `mixed_04`, `mixed_08`),
although they equal PoB. Of the 8 mismatches the threshold refuses 7 and lets one through: `def_es_evasion_armour` (coverage 0.923, EHP 1.1% off through one
conditional row). Coverage counts rows, not their effect.

## 2. Smoke search

One class (Warrior 50), one skill (`Melee1HMacePlayer` 12), the natural level 50 monster with the declared hit (level damage x 15/44 per type, chaos x 2/5,
5% crit, 0.7 s), seed 7. Pools: 4 node sets of 6 nodes drawn from the passive snapshot, 2 candidates per slot (6 for the weapon) with 2 mods each, bases from the
weapon and armour snapshots (21 of the 44 One Hand Mace bases are modeled by the engine and form the weapon pool), mods rolled at the middle. Product 2268, all
enumerated, 1944 legal (324 had no weapon: an attack skill needs one).

```powershell
python scripts/smoke_search_score.py --install $game --tools $tools $H $V2 --pool uniform  --out $D/smoke-uniform.json
python scripts/smoke_search_score.py --install $game --tools $tools $H $V2 --pool readable --out $D/smoke-readable.json
python scripts/smoke_search_score.py --install $game --tools $tools $H $V2 --pool scorable --out $D/smoke-scorable.json
```

| Pool | Ranked of 1944 legal | Coverage min / median / max |
|---|---|---|
| uniform: any node, any suiting mod | 0 (0.0%) | 0 / 1/7 / 7/15 |
| readable: every stat has a lexicon row | 0 (0.0%) | 1/18 / 2/9 / 3/5 |
| scorable: every row is one a consumer reads | 823 (42.3%) | 1/2 / 15/17 / 1 |

Top five refusal reasons by rows, uniform pool (the headline): `unapplied: open subject` 3888, `refused: no description text` 3564,
`refused: text is not a sentence shape the grammar reads` 2754, `refused: item-local stat` 2592, `unapplied: requires ...` 2430 (a condition nobody supplied).
Readable pool: open subject 7128, requires 3888, no consumer for AnyAttribute 1944, AuraMagnitude 972, ManaRegen 972. Scorable pool: `scope: needs ...` 3888.
The engine scored all 1944 legal candidates (the weapon pool is the modeled bases; a weapon with an unmodeled implicit is refused whole, `hit: mod[...]: unknown stat ...`,
which is why 23 of the 44 bases are left out). Top of the scorable pool: dps 685.2, EHP 780.6 (does not survive 10 s of the declared hit), coverage 0.95 (its rows are in
`top1_applied`); the frontier holds 4 builds.

Determinism: `scores_digest` (every candidate's score digest) and `ranking_digest` are equal between two separate 3.12.4 invocations and one 3.10.22 invocation for
the scorable pool (`9e5585d3...`, `d801d482...`), and between one 3.12.4 and one 3.10.22 invocation for the uniform and readable pools. Python 3.12 sums floats with
compensation and 3.10 does not, so `incoming.survival` differs in the last bit between them; the score rounds its survival floats to 12 significant digits for that reason.

Not done: `chayula.search.search()` is not called (it scores through `E.develop` over a synthetic `repair.Problem` and has no evaluator hook). The candidates come from
`chayula.branches.branches` and `chayula.completion.complete`, the ranking from `chayula.frontier`. Mods are drawn by stat locality only: the gear snapshot has no
spawn tags, and `slotrules` decides base categories per slot, not mods. The node sets are not connected to the class start.

## 3. Supports ceiling

```powershell
python scripts/supports_ceiling.py --install $game --tools $tools --json $D/supports-ceiling.json
```

**245 of 785 supports reachable** (every stat modeled, neutral, ignored, or refused only for a mechanic a single-hit model cannot represent: triggers 140
supports, totems 22, mines and traps 11, duration only 87, chain, fork or pierce 35; a support can have several), **22 modeled** (catalog v3 with the client stat text;
21 without it; the v2 catalog has 13 entries). 155 of the 245 have no structural blocker; the others carry added skill types that are not markers (34), a weapon
restriction (1) or a cost or reservation multiplier (74), which are not stats. 531 supports have an unmapped stat (656 distinct stats: area of effect, charges,
minions, cooldown speed, ailments, conditional damage and so on); the top 25 are in `supports-ceiling.txt`. The mapping is a table of regexes in
`scripts/supports_ceiling.py`; the `trigger` and `duration only` ones are broad (140 and 87 supports lean on them).

## 4. Earlier digests unchanged

```powershell
python scripts/check_conditions.py --install $game --tools $tools ... --allow enemy_blinded,endurance_charges   # the README command of conditions-2e216b1
python scripts/check_typed_v6.py --install $game --tools $tools ... --pob-hits $E/pob-scenarios-2e216b1/pob_hits.json --allow ...   # the README command of pob-scenarios-2e216b1
```

After `HitRequest.rewards`, the v3 wiring and the `pob_row` move: conditions records `40aeb64f34c0eb8c6deab1569fa568ce9fd9ce178bb2aab9224a0ace05e5c6f3` (25 ok,
1 allowed mismatch, 1 allowed unmapped), typed-hit/6 digest `1a7ef8f654f0b4a4ce56180c64b19e5db39cc48a3dc05931bee7bec3dd9130c7` (29 ok, 8 allowed, 2 skipped), weapon-class
line `723790ed...`, damage snapshot v2 `6a14155b...` (the v3 snapshot, `ba3a7bdc...`, is opt-in). Logs: `audit-*.txt`.

## 4b. Rate fix (review of PR #272)

The score's rate was `1e6 / duration_us`; it is now `1e6 / max(duration_us, cooldown_us)` (the replay's cooldown rule; stored uses only add an opening burst).
Parity and smoke search were rerun: 0 of the 70 parity scenarios and 0 of the 1944 candidates per pool change (none of the skills has a cooldown), so every
digest above stands (records `cdcf7014...`, smoke `9e5585d3...` / `d801d482...`). New tests: a 4 s cooldown skill and a stored-uses skill, checked against the replay's own casts.

## 5. Tests

3.12: `python -m pytest tests -q -p no:cacheprovider`. 3.10: `C:\Users\Elias\PycharmProjects\pob2-tools\.venv\pr2-validation\py310-a\Scripts\python.exe -m pytest tests -q -p no:cacheprovider`.
New: `tests/unit/test_client_score.py` and `tests/unit/test_supports_ceiling.py`. Results, both runs the full suite: Python 3.12.4 5517 passed, 185 skipped (no PoB runtime), 1 xfailed; Python 3.10.22 5517 passed, 185 skipped, 1 xfailed.
