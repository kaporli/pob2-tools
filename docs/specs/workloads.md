# Model-tier clear and boss workloads (#132 item 2, #89 item 1)

Module `pob2opt/evaluation/workloads.py`. Definitions: `benchmarks/p09-model-v1/workloads.json` (set `p09-model-workloads/1`, set hash
`1c82960f963c6f26070e8900feb92b444e3c6075f89044e9eec3b53a8fc5d7f9`). The protocol `benchmarks/p09-flicker-v1/` and its bundles are untouched.
Nothing here reads an owner recording, an encounter name, an `Observation` or Path of Building data. No existing module, stored schema or
pinned digest changes; the geometry golden test is unchanged.

The output is tier G3M: `validation: model_estimate`, `gameplay_validated: false`, label "model-tier proxy time; not actual map completion time".
A passing result says the modeled build survives the stated workload. It is not a measurement.

## Client data and assumptions

Client data: the monster level row of `catalog.monster_stats/1` (hash `896307cb...e723`, Steam build 27491293, evidence `docs/evidence/P09-MODEL/monster_stats.json`):
life, armour, evasion, accuracy, damage. The crit bonus of monsters comes from `Monster.ot` (`catalog.client_constants`) through `enemy_presets`. The radius unit
(ten units a metre) is from the geometry spec. Everything else is an assumption. Each has a value, a basis and at least one alternative, and `sensitivity` runs every alternative.

| Workload | Id | Client sources | Main assumptions (baseline) |
|---|---|---|---|
| Clear, dense | `p09-model-clear-dense` | level 80 row: life, armour, evasion, accuracy, damage | 24 targets on a grid 12 units apart, 2 stops, 300 units a leg at 100 units/s, one hit per target each 1.2 s of 100% of the level damage, physical |
| Clear, spread | `p09-model-clear-spread` | same | 12 targets on a line 60 units apart, 3 stops, same route and hits |
| Boss, open | `p09-model-boss-open` | level 80 row | one target, life 2500%, always targetable, one hit each 2.5 s of 300% damage, physical, resistances 30/30/30/20 |
| Boss, phased | `p09-model-boss-phased` | level 83 row | one target, life 4000%, targetable 0 to 20, 30 to 50 and 60 to 300 s after arrival, a 1.5 s melee stream (150%, physical) and a 6 s slam stream (400%, fire), resistances 40/40/40/20 |

Not client data, and stated as such: the life multiplier (the captured table has no rarity or variety multiplier; 100 is the stored value), monster resistances
(the table has none), the damage multiplier and type split of one hit, the attack interval, layout counts and spacing, route length and speed
(`Pathfinding.base_speed` 37 has no stated unit), the hit horizon, invulnerability windows (relative to arrival, turned into absolute route-clock windows) and the thresholds.
The choice of monster level is also an assumption; its stats are client values.

Incoming hits: one `survival_run.EnemyHit` per target and stop, `count = ceil(horizon / interval)`, phase aligned to the route clock (a source hits only while its stop is
reached and the target lives, so the first hit after arrival lands within one interval). Every living target attacks. Every hit lands unless the build opts into evasion.

## Thresholds (stated, tested)

A build passes a workload when all hold:

1. the clear completes (a boss is dead, every pack target is dead);
2. the build is alive when the last target dies (`survival_run`, death is life at 0);
3. life never falls below `threshold_min_life_pct` percent of maximum life (baseline 0);
4. the proxy time is at most `threshold_timeout_s` (baseline 90 s clear, 240 s boss);
5. the clear ends within `hit_horizon_s`, the span the incoming hits are declared for (a longer clear fails instead of escaping the hits);
6. opt-in `mana_sustain=True`: the mana pool pays every use. Mana regenerates continuously (total gain per second, capped at the pool) and a use is paid at its cast time.
   Refused with Mind Over Matter, where mana is also the damage pool, and refused for a build without mana inputs.

`BuildInputs.from_score` takes the pools, expected damage per use and use rate from a `client_score.Score`, and mana inputs from its mana report when the cost is paid in Mana.
`enemy_profile(workload, ...)` gives the enemy to score against; `scored_against` ties the damage to a workload hash and a mismatch is refused. `sensitivity` accepts a function
of the workload so a build can be rescored when the level or resistances change.

## Result

`run` returns `workload-result/1`: `proxy_clear_time_us` (clear) or `proxy_boss_time_us` (boss), `complete`, `pass`, `reasons`, `checks`, `survival`, `mana`, geometry counts,
the build inputs, every assumption value and the `not_modeled` list. The workload hash and the monster stats hash are in it.

## Acceptance

| Line | Test (`tests/unit/test_workloads.py`) |
|---|---|
| #132 item 2: explicit game-data workloads | `test_four_workloads_two_clear_two_boss_with_pinned_hashes`, `test_life_armour_evasion_and_hit_damage_come_from_the_client_table`, `test_monster_evidence_is_the_pinned_client_capture`, `test_a_snapshot_with_another_hash_is_refused` |
| #132 item 2: survival and resource thresholds | `test_dying_before_the_last_kill_fails`, `test_life_floor_threshold_is_stated_and_tested`, `test_timeout_threshold_fails_a_slow_but_alive_clear`, `test_a_clear_that_outlasts_the_declared_hits_fails_instead_of_escaping_them`, `test_incomplete_boss_fails_with_its_reason`, `test_mana_*` |
| #132 item 2: approximations stated, alternatives tested | `test_every_assumption_has_a_basis_and_an_alternative_and_none_is_missing`, `test_sensitivity_runs_every_listed_alternative_and_some_flip_the_gate`, `test_sensitivity_can_rescore_the_build_for_each_variant`, `test_variant_is_a_listed_alternative_with_a_new_hash` |
| #132 item 2: not an actual map time | `test_result_is_g3m_never_gameplay_validated_and_never_a_map_time` |
| #132 acceptance: model-only end to end, no Observation or clip | `test_a_scored_build_runs_all_four_workloads_without_observations_or_clips`, `test_strong_evidence_is_reproduced_by_the_fixture`, `test_definitions_are_model_tier_and_cite_no_recording_or_encounter` |
| #89 item 1: two clear and two boss workloads from game data and stated geometry and timing | the first and second rows, `test_dense_and_spread_use_the_geometry_presets`, `test_boss_windows_are_absolute_from_the_arrival_and_the_slam_is_a_second_stream`, `test_invulnerability_windows_make_the_boss_time_longer_than_its_damage_alone` |
| #89 item 3 (part): thresholds, timeout rule, no silent default | the thresholds row, `test_every_assumption_has_a_basis_and_an_alternative_and_none_is_missing` |

## Remaining of #132 and #89

Not done here:

* #132 item 1: the G3M and G3 reporting tiers in the contracts, with a versioned migration if stored fields change. This result carries `tier` and `validation`; no stored record gains a field.
* #132 item 3 and #89 item 2: D07's `[0,120)` and `[0,5)` windows and the community charge method are untouched; these workloads do not join them and extend no condition to them.
* #132 item 4 and #89 item 4: replacing the runtime use of the owner's Q11 names and recordings in the protocol bundles, a new protocol version with new bundle hashes, invalidating dependent evaluations, and reconciling the stale gaps after #22.
* #89 item 3: exact initial states and reference build and result hashes for the protocol suite. The workloads carry their own hashes and an invented fixture build, not the reference build.
* Monster behaviour and encounter scripting stay stated assumptions (see `scenario-geometry.md`). Skill geometry (#293) and support data (#292) are other work.
