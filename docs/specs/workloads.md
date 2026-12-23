# Model-tier clear and boss workloads (#132 item 2, #89 item 1)

Module `pob2opt/evaluation/workloads.py`. Definitions: `benchmarks/p09-model-v1/workloads.json` (set `p09-model-workloads/2`, set hash
`fd80e0b081f0da3240d91685410becadb3c5cb76a4bc08360feeb77b2283e347`). The protocol `benchmarks/p09-flicker-v1/` and its bundles are untouched.
Nothing here reads an owner recording, an encounter name, an `Observation` or Path of Building data. No existing module, stored schema or
pinned digest changes; the geometry golden test is unchanged.

The output is tier G3M: `validation: model_estimate`, `gameplay_validated: false`, label "model-tier proxy time; not actual map completion time".
A passing result says the modeled build survives the stated workload. It is not a measurement.

## Client data and assumptions

Client data, from two pinned captures (Steam build 27491293, evidence in `docs/evidence/P09-MODEL/`):

* `catalog.monster_stats/1` (`896307cb...e723`): the level row's life, armour, evasion, accuracy and damage.
* `catalog.monster_varieties/1` (`ae7841af...229d`, new, `catalog/monster_varieties.py`): `MonsterVarieties` `LifeMultiplier`, `DamageMultiplier`, `AttackSpeed`
  and `BossHealthBar`, and through `MonsterTypes.MonsterResistances` the `MonsterResistances` rows (per element the values of four rarities and the levels of the unique values). Variety display names are not kept.
* The crit bonus of monsters from `Monster.ot` (`catalog.client_constants`) through `enemy_presets`; the radius unit (ten units a metre) from the geometry spec.

Each workload pins one client variety row (index and id) and carries the rule that selects it. Target life = level life x variety `LifeMultiplier` x the stated rarity percent. One hit = level damage
x variety `DamageMultiplier` x the stated attack percent x the type split. The attack interval is the variety `AttackSpeed` read as milliseconds (the files read do not describe the unit;
1500 is the common value and rows at 1000 have `DamageMultiplier` 67, about 1000/1500, which fits it). Resistances are the type rows at the rarity and level of the workload; several rows of one element add (model choice).
The rows are an input, not an encounter model: no encounter name is a prerequisite and the ids only identify the client row.

| Workload | Id | Variety row (selection rule) | Main assumptions (baseline) |
|---|---|---|---|
| Clear, dense | `p09-model-clear-dense` | `Any` (life 100, damage 100, attack 830, no resistances) | level 80, 24 targets on a grid 12 units apart, 2 stops, 300 units a leg at 100 units/s |
| Clear, spread | `p09-model-clear-spread` | first row with life 100, damage 100, attack 1500, not a boss, resistance rows [5] (a fire resist: 30; 15 in /2 and /3) | level 80, 12 targets on a line 60 units apart, 3 stops |
| Boss, open | `p09-model-boss-open` | first boss row (BossHealthBar) with life 250, damage 250, attack 1500, no resistances | level 80, one target, always targetable |
| Boss, phased | `p09-model-boss-phased` | first boss row with life 288, damage 283, attack 1500, resistance rows [2, 11] (cold 75, lightning -30; 30 and -15 in /2 and /3) | level 83, one target, targetable 0 to 20, 30 to 50 and 60 to 300 s after arrival, a 6 s slam stream (400%, fire) |

Alternatives for sensitivity: the variety is switched to two other client rows per workload (listed in the definition); every other assumption lists at least one alternative.

Still assumptions, because the client files read do not state them:

* Rarity (superseded for new runs by #318, see client-values.md: the client's rarity multipliers are Mods rows and `WorkloadDef.with_rarity` applies them; this set keeps its pinned text): no rarity life or damage multiplier is read. The pinned schema lists `MagicMonsterLifeScalingPerLevel`, `RareMonsterLifeScalingPerLevel` and `AtlasUberMonsterLifeScalingPerLevel`, but those files are not in the installed
  client (the read fails). `MonsterVarieties` has no rarity column, `DefaultMonsterStats` none, and `Rarity` is the item table. Rarity may come through `Mods` rows, which were not traced.
  So `rarity_life_pct` is 100 (the variety's own multiplier) with 150 and 300 as alternatives.
* Which of the four resistance values a monster has. Set /4 (`p09-model-workloads/4`, the default for new runs) reads them as Normal, Magic, Rare, Unique (`catalog.monster_resistances`) and
  follows the workload's rarity: `resistance_tier` is `"rarity"`, with 4, 3 and 1 as alternatives (1 is the normal value, so it changes a baseline only with another rarity). All four workloads are normal monsters, the two bosses
  included: their varieties are boss rows, but no file states a rarity for one. `with_rarity("unique")` gives a unique boss its life, damage and resistances. Sets /2 and /3 are frozen: tier 4 at its first value.
* How a unique value goes between two of its levels (/4 only): `resistance_between_levels` is `linear`, with `step` as the alternative. It matters for a unique monster below level 76 (chaos 50), so for no baseline, only for
  `with_rarity("unique")` or tier 4 at level 75: minor 43 against 20, major 87 against 50.
* A unique major resistance is 90 from level 76. Exposure is subtracted from the 90, then the monster maximum of 75 applies: exposure of 15 or less changes nothing.
* Damage effectiveness of the monster's attack (attack percent, baseline 100), the type split of one hit, the attack time scale (Mods not traced), the boss's second (slam) stream, invulnerability windows (relative to arrival, turned into absolute
  route-clock windows), layout counts and spacing, route length and speed (`Pathfinding.base_speed` 37 has no stated unit), the hit horizon and the thresholds. The choice of monster level is an assumption; its stats are client values.
* Not applied: the type's `Armour`, `Evasion` and `DamageSpread` (units not stated), variety `Mods`.

The workload hash includes the resolved positions of the layout preset (`layout_positions`), so a change to `dense_layout` or `spread_layout` changes it.

Incoming hits: one `survival_run.EnemyHit` per target and stop, `count = ceil(horizon / interval)`, phase aligned to the route clock (a source hits only while its stop is
reached and the target lives, so the first hit after arrival lands within one interval). Every living target attacks. Every hit lands unless the build opts into evasion.
`BuildInputs.from_score` takes the evade cap and the extra evade rolls of the score (`survival["rolls"]`, #388), so the replay meets the same evade chance. The other opt-in
defence stats of a score (damage taken, reduction, block, deflection) are not carried over.

## Thresholds (stated, tested)

A build passes a workload when all hold:

1. the clear completes (a boss is dead, every pack target is dead);
2. the build is alive when the last target dies (`survival_run`, death is life at 0);
3. life never falls below `threshold_min_life_pct` percent of maximum life (baseline 0);
4. the proxy time is at most `threshold_timeout_s` (baseline 90 s clear, 240 s boss);
5. the clear ends within `hit_horizon_s`, the span the incoming hits are declared for (a longer clear fails instead of escaping the hits);
6. opt-in `mana_sustain=True`: the mana pool pays every use. Mana regenerates continuously (total gain per second, capped at the pool) and a use is paid at its cast time.
   Refused first for a Mind Over Matter build (mana is also the damage pool; tested through `from_score`), then for a build without mana inputs.

`BuildInputs.from_score` takes the pools, expected damage per use and use rate from a `client_score.Score`, and mana inputs from its mana report when the cost is paid in Mana.
`enemy_profile(workload, ...)` gives the enemy to score against; `scored_against` ties the damage to a workload hash and a mismatch is refused. `sensitivity` accepts a function
of the workload so a build can be rescored when the level or resistances change.

## Result

`run` returns `workload-result/1`: `proxy_clear_time_us` (clear) or `proxy_boss_time_us` (boss), `complete`, `pass`, `reasons`, `checks`, `survival`, `mana`, geometry counts,
the build inputs, every assumption value and the `not_modeled` list. The workload hash and the monster stats hash are in it.

## Acceptance

| Line | Test (`tests/unit/test_workloads.py`) |
|---|---|
| #132 item 2: explicit game-data workloads | `test_four_workloads_two_clear_two_boss_with_pinned_hashes`, `test_life_armour_evasion_and_hit_damage_come_from_the_client_tables`, `test_resistances_come_from_the_variety_type_rows_at_the_stated_tier`, `test_pinned_variety_rows_match_their_selection_rule_in_the_snapshot`, `test_variety_alternatives_are_other_client_rows_that_resolve_in_the_snapshot`, `test_the_resolved_layout_positions_are_in_the_hash`, `test_rarity_is_the_only_life_multiplier_left_as_an_assumption`, `test_monster_evidence_is_the_pinned_client_capture`, `test_a_snapshot_with_another_hash_is_refused` |
| #132 item 2: survival and resource thresholds | `test_dying_before_the_last_kill_fails`, `test_life_floor_threshold_is_stated_and_tested`, `test_timeout_threshold_fails_a_slow_but_alive_clear`, `test_a_clear_that_outlasts_the_declared_hits_fails_instead_of_escaping_them`, `test_incomplete_boss_fails_with_its_reason`, `test_mana_*` |
| #132 item 2: approximations stated, alternatives tested | `test_every_assumption_has_a_basis_and_an_alternative_and_none_is_missing`, `test_sensitivity_runs_every_listed_alternative_and_some_flip_the_gate`, `test_sensitivity_can_rescore_the_build_for_each_variant`, `test_variant_is_a_listed_alternative_with_a_new_hash` |
| #132 item 2: not an actual map time | `test_result_is_g3m_never_gameplay_validated_and_never_a_map_time` |
| #132 acceptance: model-only end to end, no Observation or clip | `test_a_scored_build_runs_all_four_workloads_without_observations_or_clips`, `test_strong_evidence_is_reproduced_by_the_fixture`, `test_definitions_are_model_tier_and_cite_no_recording_or_encounter` |
| #89 item 1: two clear and two boss workloads from game data and stated geometry and timing | the first and second rows, `test_dense_and_spread_use_the_geometry_presets`, `test_boss_windows_are_absolute_from_the_arrival_and_the_slam_is_a_second_stream`, `test_invulnerability_windows_make_the_boss_time_longer_than_its_damage_alone` |
| #89 item 3 (part): thresholds, timeout rule, no silent default | the thresholds row, `test_every_assumption_has_a_basis_and_an_alternative_and_none_is_missing` |

## Protocol v2 and reporting tiers (#132 items 1, 3 and 4, #89 items 2 to 4)

* Tiers: `EvaluationResult` schema version 2 carries `acceptance_tier` (G3M, G3 or null) and `observation_ids` (`docs/specs/contracts.md`, `pob2opt/domain/migrate.py`). A workload result is tier G3M and needs no Observation.
* Protocol: `benchmarks/p09-flicker-v2/` (`protocol.md`, `suite.json`) supersedes `p09-flicker-v1`, which is unchanged. It binds the four workloads above in place of the Q11 scenarios, carries `flicker_sustained_v1` and its D07 windows and `pob-community-v2` method unchanged, states exact initial states, thresholds, timeout rules and reference statuses, reconciles the v1 gaps and lists the evaluations that become stale. Check with `python scripts/p09_protocol_v2.py --verify`.

## Remaining of #132 and #89

* Reference build and result: no approved reference exists. The benchmark has a candidate configuration and a blocked diagnostic result; the workloads have invented fixtures only. A reference needs the seed (or another approved build) scored on each workload through `client_score`. That was attempted and refused (`suite.json` `reference_attempt`): the seed is PoB item text and PoB passive ids, `Build` needs client mod and graph ids, and no mapping exists without a PoB data dependency in engine code.
* Tier G3 stays empty: it needs Observation records from an independent source.
* Monster behaviour and encounter scripting stay stated assumptions (see `scenario-geometry.md`). Skill geometry (#293) and support data (#292) are other work.
