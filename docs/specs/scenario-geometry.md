# Scenario geometry and proxy clear time (#82, first PR; survival gate in the second; forks, chains, area modifiers and stat sets in the third)

Opt-in modules: `catalog/skill_geometry.py` (client data), `combat/geometry.py` and `combat/geometry_model.py` (model). No existing module,
result or pinned digest changes. The output is labelled `proxy clear time` and `not actual map clear time`.

## Client data (`catalog.skill_geometry/2`)

Read from Steam build 27491293 with the pinned tools (`python -m pob2opt.catalog.skill_geometry --install $game --tools $tools --out FILE`).
Hash `97f02ee3c1c2d55c780be56d7eb27b996ee8aab769aa3e9f1690f3bed6912076`.

* Per granted effect, primary stat set: `GrantedEffectStatSets` `ConstantStats` and `GrantedEffectStatSetsPerLevel`
  `AdditionalStats` limited to: `active_skill_base_area_of_effect_radius`, `active_skill_base_secondary_area_of_effect_radius`,
  `number_of_chains`, `projectile_base_number_of_targets_to_pierce`, `base_number_of_projectiles`,
  `number_of_additional_projectiles`, `number_of_projectiles_override`. 921 effects.
* Radius unit: `Data/StatDescriptions/meta_gem_stat_descriptions.csd` shows the radius stat with `divide_by_ten_1dp_if_required`
  and the text "metre": ten radius units are one metre. The capture refuses a file lacking either. The .csd is the evidence for the unit;
  the PoB metre check is circular (PoB's data comes from the same description) and only confirms the reading.
* Pinning: `PINNED_HASH` is the hash of the snapshot (it covers the Steam build and every source file hash).
  `capture_pinned(install, tools)` refuses a client whose capture hashes differently, so a client patch fails; `load` checks the pinned hash by default.
* Lookups are strict: `stats_at` and `skill_geometry` refuse an unknown effect id or a gem level the effect does not have (`gem_levels`).
* A stat that is both a constant and a per-level value of the same effect has no stated combination rule in the files read.
  Those effects (4: `FrostBombPlayer`, `FrostBombExileMonk2`, `EscapeShotIceFragmentPlayer`, `FragmentationRoundsRogueExileMercenary1`) are listed under `conflicts` and refused.
* `Character.ot` `Pathfinding.base_speed = 37` is recorded. The client files read here do not state its unit, so nothing uses it.
  A route declares its speed in units per second.

## Client data, third PR (`catalog.skill_geometry/3`)

New schema, new pin (`PINNED_HASH_3`, `d0eb5a9b77e971a73fab339e9dba00557aa23b78a16fc6fc59419c391a40319d`, evidence `skill_geometry_3.json`). The `/2` snapshot and its pin
are untouched and still load; part 1 of `/3` equals `/2` on every stat `/2` tracked. One effect that `/2` read is refused on `/3`:
`ArchnemesisConsecrate` (a monster effect), because a newly tracked stat is both constant and per level. Capture with `--schema 3`.

Added, all read from `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel` and `GrantedEffects.AdditionalStatSets`:

* Stats: `active_skill_base_tertiary_area_of_effect_radius`, `number_of_additional_forks_base`, `arc_chain_distance`,
  `exsanguinate_base_chain_distance`, `chaining_range_+%`, `chance_to_fork_extra_projectile_%`, and the skill's own area stats
  (`active_skill_area_of_effect_radius_+%_final`, `active_skill_area_of_effect_+%_final`, `base_skill_area_of_effect_+%`, `active_skill_base_radius_+`).
* Flags, from each stat set's `ImplicitStats`: `projectiles_fork`, `projectiles_cannot_fork`, `base_projectiles_cannot_chain`,
  `skill_cannot_chain_from_enemies`, `projectile_randomly_fork_chain_or_pierce`.
* Additional stat sets as parts 2 and up (the primary is part 1), each with its own constants, per-level values and gem levels. A stat set stands alone:
  the primary's constants are not copied into a later part (the tables do not say the game does; the reference calculation's export does, see the evidence).
  A part with a stat both constant and per level is listed under `conflicts` as `<effect>#<part>` and refused.
* Units: the secondary and tertiary radius descriptions (`specific_skill_stat_descriptions/ball_lightning/statset_1.csd` and `statset_2.csd`) use
  `divide_by_ten_1dp_if_required` and "metre", the same ten units to the metre as the primary radius. The chain distance stats have no description in the files read:
  their unit is not stated (see chain range below).
* Fork: the client has a flag (`projectiles_fork`, on the Fork support) and `number_of_additional_forks_base` ("Fork N additional times"). It states no number of
  projectiles per fork, no fork angle and no range after a fork.

## Model (`combat/geometry.py`)

Client facts: the radius, chain, pierce and projectile counts and their unit. Everything marked **model choice** below is not client data.

Integer units: positions and radii in radius units, speed in units/s, time in microseconds.

Declared scenario inputs (not game data): the layout (`Place` list, or `dense_layout` grid / `spread_layout` line from a declared spacing),
aim policy, `hit_delay_us`, `damage_per_hit`, cast interval, route legs and speed, per-target `windows`.

* Area use: every living target within the radius (**model choice**: boundary inclusive, squared integer distance) of the center. Center is the aim point (the living
  target position covering most targets) or, with `center="primary"`, the position of the target nearest that aim. The client sets no target
  count for an area hit, so none is applied. Each target in the area takes one hit per use.
* Contact use (projectile, pierce, chain): **model choices**: selection is the nearest targets to the caster, and
  `contact_cap = projectiles * (1 + pierce + chains)` is a distinct-target ceiling. `projectiles` is
  `number_of_projectiles_override` when present (**model choice**: override beats base plus additional), else
  `base_number_of_projectiles + number_of_additional_projectiles`, else 1. This is a ceiling: each projectile hits one target, pierces `pierce`
  more and chains `chains` times, one new target per hit. It is never exceeded. Chain range and projectile paths are not modeled, so the count
  hit is the ceiling or the layout size, whichever is smaller. This is an upper bound on targets hit.
* Several projectiles on one target (shotgun): with fewer selectable targets than projectiles, one hit per target would undercount.
  `Cast.stacking="refuse"` (default) raises. `"stack"` (**model choice**) gives the extra projectiles to the selected targets round-robin,
  nearest first, one more hit each; every hit deals damage. Whether the client lets several projectiles hit one target is not settled here.
* `mode="area"` on a skill with no area radius is refused.
* Contact use and invulnerability: an untargetable target is skipped and the use goes to the next target. This is a declared choice; the
  client files read here do not say whether a projectile is consumed by an invulnerable target. Area uses record the blocked hit instead.
* Targetability: windows are absolute microseconds on the route clock (0 at route start, travel and waiting included). A target with `windows` takes damage only inside a half-open window at hit time. Outside it, an area use records a blocked hit
  with zero damage and a contact use cannot select it. If no living target is targetable, the actor waits (counted as `wait_us`) for the next
  window start; with none left the run is incomplete.
* Route: each stop has a leg distance, travelled at the declared speed (microseconds rounded up), then the stop's layout is fought. Clear time
  is travel plus waiting plus fight. A fight ends at the hit that kills the last target.
* `skill_geometry(..., radius_units=)` still takes a radius as a declared value.

### Third PR additions (opt-in; a plain `skill_geometry` call and every first-PR result are unchanged)

Needs a `/3` snapshot. Marked **client**, **model choice** or **declared**.

* Parts. `part=k` selects a stat set (**declared**). Without it, the only part that carries any tracked stat is used; several such parts are refused. Radii:
  A later part that lists none of a projectile, pierce or chain count the primary set has refuses contact uses (it is never read as one projectile); area uses are unaffected. `inherit_counts=True` (**declared**) makes the part take the primary's counts it does not list. The reference export repeats the primary's count in 9 of 16 such parts and not in 7, so no rule is assumed. `SkillGeometry` holds the primary, secondary and tertiary radius of the part; an area use takes `Cast.radius` (**declared**, default primary) and is refused when the part lacks it.
* Fork count (**client** flag and stat, **model choice** for the sum): `forks = (1 if projectiles_fork) + number_of_additional_forks_base`, 0 under `projectiles_cannot_fork`.
  `supports=((effect id, level), ...)` adds a support's chains, additional projectiles, additional forks and pierce to the skill's, and its fork flag (**model choice**: counts add).
  Only part 1 of a support is read: a support's counts live in its primary stat set and the files read here give no rule for combining several of its sets. A skill with a fixed projectile count (`number_of_projectiles_override`) refuses a support's additional projectiles, because the override replaces the sum. A support with any other tracked stat, and any random fork, chain or pierce (`projectile_randomly_fork_chain_or_pierce`, `chance_to_fork_extra_projectile_%`), is refused.
  The ceiling is `projectiles * (1 + forks) * (1 + pierce + chains)` (**model choice**: a fork adds one projectile with the same pierce and chain budget).
  Chains are 0 under `base_projectiles_cannot_chain` or `skill_cannot_chain_from_enemies` (**client** flags).
* Chain range. Declared: `chain_range_units`. Or the client's chain distance stat times (100 + `chaining_range_+%`) / 100, floored, with `client_chain_range=True`;
  the unit is taken as the radius unit (**model choice**, not stated by the files read). A projectile skill with the Chain support has no distance stat in the files read,
  so its range stays declared. Not both, and none is guessed.
* Path model (`Cast.paths = geometry_model.Paths(...)`, contact uses only; without it the nearest-to-caster ceiling model above applies). All **model choices**:
  each projectile's first target is the k-th nearest to the caster, all first hits come before any pierce, chain or fork; then in projectile order the projectile
  pierces up to `pierce` unhit targets beyond its target within `pierce_half_width_units` of its line, nearest along the line first, then chains `chains` times, each to the
  nearest unhit target within the chain range of the last target (boundary inclusive, none: it stops). At its first hit it forks `forks` times: each fork starts at that
  target and goes to the nearest unhit target within `fork_range_units`, then pierces and chains like the original; a forked projectile does not fork again.
  A target is hit once. The result never exceeds the ceiling. The pierce half width and the fork range are **declared** (the files read give neither); a skill that
  pierces or forks without them is refused, as is one that chains without a range. Few targets for the projectiles follow the stacking rule above.
* Radius after area modifiers (`skill_geometry(..., area_rows=)`). Rows are `(source, name, kind, value)` with name `AreaOfEffect` (the stat lexicon's "area of effect"). `geometry_model.area_rows(breakdown)`
  takes them from a hit: the rows the hit model left unread but in scope and with their conditions met; out-of-scope rows (`scope: needs ...`) and unmet conditions are excluded by the hit model's own rule.
  Multiplier (**model choice**): (100 + sum of INC) / 100 times the product of (100 + MORE) / 100. Radius (**model choice**, matched to a reference calculation, not client data):
  `floor(radius * floor(100 * sqrt(multiplier)) / 100)`. The same multiplier scales the secondary and tertiary radius: that part has no oracle (the reference output checked only the primary radius) and is a model choice. Refused: a declared `radius_units` with rows (a declared radius is final),
  a skill that has its own area stats (they are not applied), a non-positive multiplier. The rows are a scenario input: they are saved with the scenario so a replay reproduces the radius.

## Survival gate (`combat/survival_run.py`, opt-in)

`simulate(route, geom, cast, survival=Scenario(defences, rules, Workload(hits), Recovery()))`. Without `survival` the result is unchanged:
`survival: {modeled: false, practical_gate: false}`. There is no P09 survival-pressure spec, so the incoming workload is a **declared scenario input**.

Declared: `EnemyHit(at_us, hit, count, interval_us, stop, source)`, where `hit` is an `incoming.Hit` (damage per type, accuracy, crit, penetration, overwhelm).
`at_us` is on the route clock; `count` hits repeat every `interval_us`. A `source` (target name at route stop `stop`, a pack member or the boss) hits only from
the moment that stop is reached until that target dies; without a source the hits run on the clock. At most 100000 expanded hits; a source that is not a target
of its stop is refused. `Recovery(life_per_s, energy_shield_per_s, mana_per_s)` is declared and defaults to 0.

Client or existing engine: the pools come from the build (`incoming.Defences`: life, energy shield, mana with `mana_share=100` for Mind Over Matter), and each hit goes
through `incoming.taken_per_hit` (armour, resistances, penetration, overwhelm, expected crit) and its pool order (`_reduce`: energy shield, then mana, then life; chaos first).
Mana regeneration may be taken from `mana_model.regeneration` (client rate) and passed as `mana_per_s`.

Result `survival`: `modeled: true`, `died_at_us` (None if alive), `completed` (clear complete and alive), `practical_gate`, `reason`, `hits_applied`, `hits_skipped`
(not active), `end_us`, `life_left`, `energy_shield_left`, `mana_left`, `min_life`, `not_modeled`. Death is life at 0. The gate is false when the build dies (reason
"build dies at T us before the last target dies" on a complete clear) and when the clear is incomplete.

Model choices (the client files read here settle none): every declared hit lands, evasion is not applied (worst case); incoming resolves before the player's kill at the
same instant, so a hit at the end of the clear counts and a source hits up to the instant it dies; recovery is continuous, capped at the pool; invulnerability windows
(`Place.windows`) stop only the player's damage, incoming hits go on unless the source is declared dead; the timeline steps every hit, exactly.
Not modeled by default: life regeneration and energy shield recharge from client data (0 unless declared, see the next section), evasion, block, suppression, recoup, leech, flasks, damage taken modifiers,
enemy behaviour, hits from targets while the player travels (declare them without a source).

Oracle (`scripts/check_survival_run.py`, PoB 0.26.0 2e216b1 as test oracle, 63 saved defence rows): one hit repeating, no recovery. The timeline's hits to die equal
ceil(NumberOfMitigatedDamagingHits) on 61 rows and ceil(TotalNumberOfHits) on the 48 of them with no evade chance. Two rows (165.9 and 161.65 PoB hits) are batched by PoB after 50
iterations; the exact timeline gives 170 and 171 and they are listed, not compared. Replay without PoB: `test_pob_hits_to_die_replay`. Evidence: `docs/evidence/P09/survival-run`.

### Recovery and avoidance (#286, opt-in)

`Recovery.from_report(recovery_model.report(rules, life, energy_shield, rows, raw, conditions, counts))` gives the timeline the build's Life regeneration and Energy Shield
recharge; `Scenario(..., evasion=True)` scales each hit by its chance to land. Both default off: the result, the golden file and every digest are unchanged. An opted-in result gains
`recovery` (rates, delay, `from_client`) and `avoidance` (what is on and off) and its `not_modeled` list drops the lines that were opted in.

Client: the recharge rate is Character.ot `energy_shield_recharge_rate_per_minute_%` (750, 12.5% of maximum a second); the delay is GameConstants `BaseShieldRegenCooldownTimeMs` (4000);
Character.ot has no inherent Life regeneration, so the base is 0 and only modifiers give any. Modifiers are the lexicon rows (`LifeRegen`, `LifeRecoveryRate`, `LifeRegenFlat`, `LifeRegenPercent`,
`EnergyShieldRecharge`, the Energy Shield recovery rate) and the client stat ids the lexicon refuses, read by id: `base_life_regeneration_rate_per_minute`, `life_regeneration_rate_per_minute_%`,
`energy_shield_recharge_starts_X_ms_sooner` ("-X seconds to base Energy Shield Recharge delay"), `energy_shield_delay_-%` ("faster start of Energy Shield Recharge"), `no_life_regeneration`.
The recharge delay needs a `catalog.client_constants/2` snapshot (`capture(..., recovery=True)`, `--recovery`); `/1` snapshots, their hashes and `capture` by default are unchanged, and the
model refuses when the delay is absent. Evasion reuses `incoming.evade_chance` (the client cap 95).

Engine model choices (the client files settle none): Life regeneration = (flat + percent of maximum Life) x (1 + summed increases) x more, rounded to 0.1; Energy Shield recharge = maximum x rate x
(1 + recharge increases) x more x (1 + recovery rate increases), rounded to 0.1; delay = (client delay - "sooner" seconds) / (1 + faster start percent), at least 0. In the timeline the recharge adds
its rate per second once the delay has passed since the last hit that took energy shield or life, until the pool is full or the next such hit (linear, not a share of the missing amount); a hit
that only takes Mana does not restart it; Life regeneration is continuous. Evasion is an expected value (damage x chance to land) and a hit with any chance to land restarts the delay. Conditional
rows count only for declared conditions and are listed in `left_out` otherwise.

Off, not computed from client data: block (Character.ot holds only the cap, `object_inherent_base_maximum_block_%` 50, and no block chance is computed), deflection (`BasePercentDamageDeflected` 40 is a
magnitude; no chance is computed), suppression. Not read (listed in `unread`): flat and percent Energy Shield regeneration, the recharge delay override, delay per combo, recharge triggers,
life that recharges like Energy Shield, degeneration. Keystones that name no life regeneration or recharge model (Zealot's Oath, Eternal Youth, Alternate ES Recovery) stay refused.

Oracle (`scripts/check_recovery_pob.py`, PoB 0.26.0 2e216b1 as test oracle): `LifeRegen`, `EnergyShieldRecharge`, `EnergyShieldRechargeDelay` equal on 78 variants (7 scenarios, baseline and passive
nodes with recovery modifiers, alone and together); the client rate 12.5%/s and delay 4 s equal PoB's. Node 17973 is a switchable node: PoB gives a Witch its alternate option, the engine's passive reader
does not, so the Witch scenarios leave it out. Evasion has no PoB timeline: the saved survival rows with an evade chance check that the expected-value timeline kills the build in ceil(TotalNumberOfHits) hits on all 13 (the batched rows excluded). The incoming crit chance uses the same crit confirmation as typed-hit/3 (#135): a hit lands with chance 1 - e and crits only if a second roll also passes evade, so a landed hit crits with chance c x (1 - e) and the expected loss is damage x (1 - e) x (1 + c x (1 - e) x bonus); `test_incoming_crit_is_confirmed_against_evade`.
Replays without PoB: `test_pob_recovery_replay`, `test_pob_total_hits_replay_with_expected_evasion`. Evidence: `docs/evidence/P09/recovery`.

## Not modeled

Hit overlap between a projectile and its explosion, movement while casting, monster behaviour, chain or fork from terrain, a skill's own area stats and
range-scaled radii, a fork angle, forks of forked projectiles, support eligibility (the caller declares which supports apply), one stat set's use of another's constants.
The pierce half width, the fork range, the chain range of a projectile skill and the area rows are declared inputs.

Model-tier clear and boss workloads built on this module (definitions, thresholds, sensitivity): `docs/specs/workloads.md`.

## Acceptance of #82

| Line | Status | Test (`tests/unit/test_scenario_geometry.py`) |
|---|---|---|
| Dense/spread workloads with explicit layout and a declared hit model | done | `test_presets_and_validation`, `test_area_hits_follow_overlap`, `test_dense_clears_faster_than_spread` |
| Hit overlap and target caps | done as a declared model: client radius, counts and unit (checked against PoB 0.26.0 as oracle), with the model choices above (cap formula, inclusive boundary, nearest-to-caster selection, stacking) | `test_contact_never_exceeds_cap`, `test_contact_cap_bounds_each_use_in_a_run`, `test_shotgun_on_few_targets_is_refused_or_stacked`, `test_unknown_effect_and_missing_level_refused`, `test_hit_exactly_at_window_end_is_blocked_and_start_is_open`; oracle in `docs/evidence/P07/geometry-2e216b1` |
| Movement contributes to clear time | done | `test_movement_contributes_to_clear_time` |
| Damage during invulnerability contributes zero | done | `test_invulnerable_boss_takes_no_damage_and_only_windows_count`, `test_boss_dies_across_two_windows` |
| Multi-target effects cannot hit more targets than allowed | done | `test_contact_never_exceeds_cap` |
| A build dying before completion fails | done, against a declared workload | `test_dies_before_completion_fails`, `test_survives_passes`, `test_death_in_an_incomplete_run_is_reported`, `test_incomplete_clear_fails_with_its_reason`, `test_hit_at_the_instant_of_the_last_kill_counts`; oracle `test_pob_hits_to_die_replay` |
| Incoming damage / resource pressure per P09 | done as a declared workload (no P09 spec): hits, recovery, Mind Over Matter mana | `test_recovery_between_hits_saves_the_build`, `test_mind_over_matter_mana_is_spent_before_life_and_regenerates`, `test_mitigation_applies_to_each_hit`, `test_invulnerability_windows_do_not_stop_incoming_damage`, `test_source_hits_end_when_the_source_dies` |
| Not labelled actual map clear time | done | `test_label_and_survival_scope` |

Third PR, `tests/unit/test_geometry_paths.py`:

| Piece | Source | Tests |
|---|---|---|
| Schema /3, parts, flags, old pin still loads | client | `test_project_v3_keeps_flags_parts_and_flags_a_part_conflict`, `test_v2_projection_is_unchanged_in_shape`, `test_part_lookup_and_refusals`, `test_v2_snapshot_has_no_extra_parts`, `test_both_pinned_snapshots_load_and_agree_on_the_primary_set`, `test_a_plain_call_on_a_v3_snapshot_reads_the_primary_set_as_before` |
| Fork count and ceiling | client flag and stat, model sum | `test_fork_count_from_flag_additional_and_supports`, `test_supports_add_counts_and_unknown_support_stats_are_refused`, `test_forks_raise_the_ceiling`, `test_ceiling_path_takes_more_targets_with_forks` |
| Chain range and chain paths | client stat or declared, model path | `test_chain_range_from_client_declared_or_refused`, `test_chain_goes_to_nearest_unhit_target_within_range`, `test_chain_stops_when_nothing_is_in_range_and_boundary_is_inclusive`, `test_chain_never_returns_to_a_hit_target_or_takes_another_projectiles_first_target`, `test_chains_without_a_range_are_refused_in_the_path_model`, `test_path_hits_never_exceed_the_ceiling`, `test_few_targets_and_projectiles_follow_the_stacking_rule_in_paths`, `test_paths_run_in_a_simulation_and_chains_kill_a_line_in_one_cast` |
| Pierce and fork paths | model, declared width and range | `test_pierce_follows_the_line_within_the_declared_width`, `test_pierce_only_goes_forward_along_the_line`, `test_fork_sends_extra_projectiles_from_the_first_hit_within_the_declared_range` |
| Radius after area modifiers | model, matched to the reference | `test_area_multiplier_adds_increases_and_multiplies_more`, `test_scale_radius_matches_the_reference_values`, `test_scale_radius_edges`, `test_area_rows_take_in_scope_rows_the_hit_leaves_unread`, `test_area_rows_also_take_applied_rows`, `test_skill_radii_scale_together_and_refusals`, `test_a_modified_radius_changes_who_is_hit` |
| Secondary and tertiary radii, extra stat sets | client, declared part and radius | `test_part_selection_and_ambiguity`, `test_area_use_takes_the_declared_radius`, `test_simulation_uses_the_cast_radius_for_aim` |
