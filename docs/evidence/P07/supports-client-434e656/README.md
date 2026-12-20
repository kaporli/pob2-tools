# #292: support rows from the client stat text: evidence

Base: origin/main after #294 (52ffc9f), Steam build 27491293. Spec sections: `docs/specs/pob-free-inventory.md` (T4, "#292"), `docs/specs/client-score.md` (Support catalog v3).
`PYTHONPATH` is `pob2-optimizer;scripts`; `$game`, `$tools`, `$H`, `$E` are those of `docs/evidence/P07/pob-free-2-8782e4d/README.md` and `docs/evidence/P07/keystones-2e216b1/README.md`
(their `$H` now carries the new damage hash). Python 3.12.4 and 3.10.22.

## What changed

The v1/v2 support table (`_STATS`, `_SPECS`, `_NEUTRAL` of `catalog/hit_supports.py`) is out of the engine; it is `scripts/support_stat_table.py`, a test reference.
Support rows come from the client stat text of the gem description files (`gem_stat_descriptions.csd`, then `meta_gem_stat_descriptions.csd`, then the files the other readers use)
through lexicon version 3 (`catalog/fixtures/stat_lexicon_support.json`) and the stat id grammar, on the v3 catalog. The global text (`client_stats.load`, lexicons 1 and 2) is unchanged: the gem files are read by a
separate channel (`client_stats.capture_support`, `load_support`), so the passives, gear, jewels and keystones snapshots keep their hashes.
`project_supports(.., "v1" or "v2")`, `typed_v3.capture(.., supports="v2")` and `DamageReplay` on a snapshot holding their entries are refused with a pointer to v3. `typed_v3.capture` and `from_client` default to v3.
Two rules of `stat_class` moved from the table to the text: a hit damage id with an ailment word (`deadly_poison_hit_damage`) and an id with a blocked word that is in the support's own name (`nova_projectiles`)
are modeled when the client text agrees with the id. The neutral stats are now a rule on the id (`_GEOMETRY`: `support_*area_of_effect_+%[_final]` and `wall_maximum_length_+%`), not a list of 3: it matches 9 ids in this build (8 area of effect ids and wall length; `wall_maximum_length_+%` has no text).
The effects that are modeled with a neutral stat are the same 3 as with the table (geometry ids are exempt from the text check, listed in `hit_supports.stat_class` and `client-score.md`) (`SupportConcentratedAreaPlayer`, `SupportWallFortressPlayer` and `...Two`); the other 6 area ids sit on supports with no modeled damage stat, which stay refused. The attack speed of Melee Physical is a modeled Speed row with no Melee scope (the text says only "[Attack] Speed"). It relies on the gem being melee-restricted: `SupportMeleePhysicalDamagePlayer` allows only `Melee`, and the engine checks that restriction (`scale` refuses a skill without the type; test `test_tag_mismatch_and_excluded_type_refused`).

## Per stat (`python scripts/check_support_table.py --install $game --tools $tools --json support-table.json`, `support-table.txt`)

20 of the 26 table stats equal the client row (kind, damage types, required tags); 2 of the 3 neutral stats are neutral. Comparison digest `bf2149c4...`.
The 6 that differ are text against table, not engine regressions: the text names a scope the table left out (`slow_cast` Spell, `sunblast` Hazard, `wall_fortress` Hit, `controlled_destruction` Spell on top of Hit),
the table had a scope the text lacks (`additional_fissures` Hit), and `trigger_meta_gem_damage_+%_final` is a meta gem stat that the support grammar refuses (its id is not support-scoped).

| Stat | Client text (gem files) | Table | Client row | Equal |
|---|---|---|---|---|
| `support_gem_elemental_damage_+%_final` | Supported Skills deal {0}% more Elemental Damage | MORE [cold, fire, lightning] tags - | MORE [cold, fire, lightning] tags - | yes |
| `support_controlled_destruction_spell_damage_+%_final` | Supported Spells deal {0}% more Hit Damage | MORE all tags [Hit] | MORE all tags [Hit, Spell] | no |
| `support_steel_infusion_elemental_damage_+%_final` | Supported Skills deal {0}% more Elemental Damage | MORE [cold, fire, lightning] tags - | MORE [cold, fire, lightning] tags - | yes |
| `support_attack_skills_elemental_damage_+%_final` | Supported Skills deal {0}% more Elemental Attack damage | MORE [cold, fire, lightning] tags [Attack] | MORE [cold, fire, lightning] tags [Attack] | yes |
| `support_melee_physical_damage_+%_final` | Supported Skills deal {0}% more Melee Physical Damage | MORE [physical] tags [Melee] | MORE [physical] tags [Melee] | yes |
| `support_cold_and_fire_damage_+%_final` | Supported Skills deal {0}% more Cold and Fire Damage | MORE [cold, fire] tags - | MORE [cold, fire] tags - | yes |
| `support_cold_and_lightning_damage_+%_final` | Supported Skills deal {0}% more Cold and Lightning Damage | MORE [cold, lightning] tags - | MORE [cold, lightning] tags - | yes |
| `support_fire_and_lightning_damage_+%_final` | Supported Skills deal {0}% more Fire and Lightning Damage | MORE [fire, lightning] tags - | MORE [fire, lightning] tags - | yes |
| `support_area_concentrate_area_damage_+%_final` | Supported Skills deal {0}% more Area Damage | MORE all tags [Area] | MORE all tags [Area] | yes |
| `support_advancing_assault_projectile_damage_+%_final` | Supported Skills deal {0}% more Projectile Damage | MORE all tags [Projectile] | MORE all tags [Projectile] | yes |
| `support_retreating_assault_melee_damage_+%_final` | Supported Skills deal {0}% more Melee damage | MORE all tags [Melee] | MORE all tags [Melee] | yes |
| `support_additional_fissures_damage_+%_final` | Supported Skills deal {0}% more Damage | MORE all tags [Hit] | MORE all tags - | no |
| `support_deadly_poison_hit_damage_+%_final` | Supported Skills deal {0}% more Damage with Hits | MORE all tags [Hit] | MORE all tags [Hit] | yes |
| `support_deep_cuts_hit_damage_+%_final` | Supported Skills deal {0}% more Damage with Hits | MORE all tags [Hit] | MORE all tags [Hit] | yes |
| `support_stronger_ignites_hit_damage_+%_final` | Supported Skills deal {0}% more Damage with Hits | MORE all tags [Hit] | MORE all tags [Hit] | yes |
| `support_auto_shotgun_damage_+%_final` | Supported Skills deal {0}% more Damage | MORE all tags - | MORE all tags - | yes |
| `support_deliberation_damage_+%_final` | Supported Skills deal {0}% more Damage | MORE all tags - | MORE all tags - | yes |
| `support_hourglass_damage_+%_final` | Supported Skills deal {0}% more Damage | MORE all tags - | MORE all tags - | yes |
| `support_multiple_damage_+%_final` | Supported Skills deal {0}% more Damage | MORE all tags - | MORE all tags - | yes |
| `support_nova_projectiles_damage_+%_final` | Supported Skills deal {0}% more Damage | MORE all tags - | MORE all tags - | yes |
| `support_slow_cast_spell_damage_+%_final` | Supported Spells deal {0}% more Damage | MORE all tags - | MORE all tags [Spell] | no |
| `support_spell_cascade_damage_+%_final` | Supported Skills deal {0}% more Damage | MORE all tags - | MORE all tags - | yes |
| `support_sunblast_hazard_hazard_damage_+%_final` | Hazards created by Supported Skills deal {0}% more Damage | MORE all tags - | MORE all tags [Hazard] | no |
| `support_wall_fortress_hit_damage_+%_final` | Supported Skills deal {0}% more damage with Hits | MORE all tags - | MORE all tags [Hit] | no |
| `trigger_meta_gem_damage_+%_final` | Socketed Skills deal {0}% more Damage | MORE all tags - | refused: not a support-scoped stat id | no |
| `damage_+%` | Supported Skills deal {0}% increased Damage | INC all tags - | INC all tags - | yes |
| `support_concentrated_effect_skill_area_of_effect_+%_final` | Supported Skills have {0}% more Area of Effect | neutral | neutral (id rule) | yes |
| `support_melee_physical_damage_attack_speed_+%_final` | Supported Skills have {0}% more Attack Speed | neutral | modeled: a Speed row (attack speed MORE) | no |
| `wall_maximum_length_+%` | none | neutral | neutral (id rule) | yes |

## Moved digests

Cause of all of them: the damage snapshot holds the v3 support entries read from the client text (24 effects, the v2 snapshot had 13), so its hash moves, every pin that carries it moves, and scored builds use the rule `typed-hit/8`
(it was `typed-hit/6`).

| What | Old | New | Cause |
|---|---|---|---|
| damage snapshot, `--damage-hash` | `6a14155b19d40b406f2bf4921e5e223a403cac8bea13b49855dc55a332eb2cb7` | `890901cb5773c713b38b3a02d48ff7826754cafc91904cb37582aa3ca12b4e9f` | v3 entries instead of the v2 table. Against the v3 snapshot of #291 (`ba3a7bdc...`): lost `SupportPrecisionPlayer` and `...Two` (the gem text says "while a Supported Skill is active", a condition the id lacks: refused); gained `SupportBloodlustPlayer`, `SupportFreshClipPlayer` and `...Two`, `SupportRigwaldsFerocityPlayer` (their scope word had no readable text before) |
| `typed_damage/1` snapshot (`typed_damage.capture`, pinned in `docs/specs/typed-damage.md`) | `56872b62ea853fad6a5a7deceaead934b4586aea9b643fdb6f87e6d76f3370e5` | `bf4ccc43a283ba005762ffe9e6203efaa2c42e5bfaa59336e8a5b8b5dae54c17` | `typed_damage.build` no longer projects the v1 support entries: `supports` is `[]` (a v1 entry is refused by `DamageReplay`). The typed-hit/1 audit (`check_typed_replay.py`) requests those supports and is retired as a run |
| `typed_damage/2` snapshot (`stat_sets.capture`, pinned in `docs/specs/stat-sets.md`) | `29c13dcfbf208eb15029a83e9d5774ba1e196d0894679b0d8762180b7afc4526` | `72d14141243eab54ddc7f5ae480b44181db7cfbe39f16153f8a1e351caf229d1` | same cause (the old values reproduce on the base tree) |
| smoke `scores_digest`, 13 runs | below | below | the damage pin and the rule id are in every score digest; top 5, counts, coverage and every other output field are equal to the run of the PR before |
| smoke `ranking_digest`, scorable pools | `6753e9b1...`, `995dfeec...` | `dbfa5cc9...`, `64fc91f2...` | it embeds the per-score digests |
| support wording map (`client_score.support_wording_hash`) | `91fdbf56...` | `721d2ab22b785f37b4f4ba33b829846172bc7a408b3f179c5cf03a761bfe729d` | the wording now comes from the gem files ("against Immobilised Enemies") and the map has the Bloodlust stat |
| keystones oracle output lines | `typed-hit/6` | `typed-hit/8` | the rule label only; the numbers are equal (434 lines differ in the label) |
| scoring parity printed count | 29 of 45 ranked | 28 of 45 | `pob/lightning_arrow_conc_area` (Concentrated Area): coverage 1.0 to 0.0, hit and DPS equal. The v2 catalog skipped the Area-scoped row silently; v3 lists it as `scope: needs Area`. `docs/evidence/P07/score-2e216b1/parity-v3.txt` showed this for the opt-in v3; the records digest is the same |
| supports ceiling | 245 of 785 reachable, 22 modeled | 264 of 785, 24 modeled | the gem files give text for more support stats, and the geometry rule makes 9 area and length ids neutral (`supports-ceiling.*` of `score-2e216b1` and `coverage-gap-cfbc04d` are the new outputs) |

Smoke runs (commands of `coverage-gap-cfbc04d`, `coverage-3-d7aa14a` and `score-2e216b1` with the new `--damage-hash`; `smoke-digests-before.json` is the previous evidence, `smoke-digests-after.json` the new one).
Python 3.12 ran all 13. Python 3.10 ran only 5 (warrior-uniform, warrior-readable, warrior-scorable, sorceress-uniform, sorceress-scorable) and gives the same digests as 3.12 for those; the other 8 were not run on 3.10.

| Run | scores_digest old | scores_digest new | ranking_digest |
|---|---|---|---|
| warrior-uniform | `c072c515...` | `2f85401b...` | equal |
| warrior-readable | `a7bb9485...` | `15b7c186...` | equal |
| warrior-scorable | `9e5585d3...` | `49a438e8...` | `6753e9b1...` to `dbfa5cc9...` (it embeds the per-score digests) |
| warrior-filtered | `f7196ad8...` | `76cb480e...` | equal |
| warrior-r3 | `bf1e86b5...` | `2832bd88...` | equal |
| warrior-r3-filtered | `d5c66420...` | `6856f3e2...` | equal |
| warrior-r3-filtered-state | `1fb06548...` | `b6e93b6f...` | equal |
| sorceress-uniform | `5acb070d...` | `e6fdf028...` | equal |
| sorceress-scorable | `9881c9af...` | `868d0969...` | `995dfeec...` to `64fc91f2...` (it embeds the per-score digests) |
| sorceress-filtered | `49e01528...` | `9ef50a28...` | equal |
| sorceress-r3 | `d32803d0...` | `65890750...` | equal |
| sorceress-r3-filtered | `17098dbf...` | `c979babd...` | equal |
| sorceress-r3-filtered-state | `d21474bb...` | `6da9c4dc...` | equal |

The `smoke-*.json` files of `score-2e216b1`, `coverage-gap-cfbc04d`, `coverage-3-d7aa14a` and `crit-intimidate-851cf6d` (and the two `.txt` copies) carry the new pin and digests; the two `baseline-arc-*.json` of
`coverage-gap-cfbc04d` are runs of an older tree and keep their values. The READMEs of those directories and of `conditions-2e216b1`, `jewels-2e216b1`, `keystones-2e216b1`, `lexicon-2e216b1`, `pob-scenarios-2e216b1` and `mana-2e216b1` have a digest note and the new `--damage-hash`.

## Unchanged

Equal to `pob-free-2-8782e4d` (`audit-*.txt` here, run on the merged tree): typed-hit/6 audit `1a7ef8f654f0b4a4ce56180c64b19e5db39cc48a3dc05931bee7bec3dd9130c7` (output byte equal; its regression engines read the snapshot without supports, the PoB scenarios
read it whole, so the support scenarios run as typed-hit/8 and agree as before), defences 48/48 `462c994a...`, 39/39 `d6f2bea7...`, lexicon `505cba5d...`, conditions `40aeb64f...` (`check_conditions.py` takes `typed-hit/8` as its rule).
Scoring parity records `cdcf70147649642d66773b6749ca41c5430710f19572cf6f9bdd2f78d0c62ce5` (28 of 45 ranked, see above). Class base `01f0657d...`, passives `ae8a3f68...`, gear `188fa6d2...`, constants `6eb8b1b7...`, armour `1b9e2eb9...`,
geometry `97f02ee3...`, conversions `9011172d...` do not read the support catalog and are untouched.
Retired as a run, no new value: the typed-hit/1 audit (`check_typed_replay.py`) and the typed-hit/3 audit (`check_typed_v3.py`, noted in `docs/specs/crit-accuracy.md`): its support scenarios replay the v1/v2 catalogs at typed-hit/3.

## PoB oracle comparisons (saved PoB results replayed; `oracle-*.txt`)

| Check | Result | Before |
|---|---|---|
| keystones | `{'ok': 193}` | 193 ok |
| jewels | `{'ok': 102, 'allowed:mismatch': 1}`, records `b3cf9b28...` | 102 + 1, same records |
| round 3 (crit, Intimidate) | `{'ok': 26, 'node not in PoB tree': 2}`, records `e12b06f5...` | 26 + 2, same records |
| mana | `{'ok': 84}` | 84 ok |
| recovery | `{'ok': 78}` | 78 ok |
| recovery with node options (`--passives-options-hash efe2941b...`) | `{'ok': 84}` | 84 ok |

No new mismatch. The commands are those of `pob-free-2-8782e4d/README.md` (and `docs/evidence/P09/recovery`, `docs/evidence/P09/switchable`) with the new `--damage-hash`.

## Tests

`python -m pytest -q tests` on the merged tree (after #294): 3.12.4 5866 passed, 185 skipped, 1 xfailed; 3.10.22 5866 passed, 185 skipped, 1 xfailed.
Rewritten for v3: `test_hit_supports.py` (structure and `scale` over synthetic tables and client text), `test_hit_supports_v3.py`, `test_typed_replay.py`, `test_crit_accuracy.py` (the retired catalogs are refused), `test_typed_hit5.py`,
`test_client_score.py` (a `cannot_crit` support and a scope-tag row at typed-hit/8). New: `test_support_text.py` (the English text filter, the support-first text, lexicon version 3).
