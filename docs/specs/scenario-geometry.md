# Scenario geometry and proxy clear time (#82, first PR; survival gate in the second)

Opt-in modules: `catalog/skill_geometry.py` (client data) and `combat/geometry.py` (model). No existing module,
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
* Radius after area modifiers is not computed. `skill_geometry(..., radius_units=)` takes it as a declared value.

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
does not, so the Witch scenarios leave it out. Evasion has no PoB timeline: the saved survival rows with an evade chance check that the expected-value timeline kills the build in ceil(TotalNumberOfHits) hits on all 13 (the batched rows excluded).
Replays without PoB: `test_pob_recovery_replay`, `test_pob_total_hits_replay_with_expected_evasion`. Evidence: `docs/evidence/P09/recovery`.

## Not modeled

Fork (the client has flags, no count stat in the tables read), secondary and tertiary radii in hit selection, projectile paths and ranges, chain range,
multiple stat sets (parts above 1), area modifiers, hit overlap between a projectile and its explosion, movement while casting, monster behaviour.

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
