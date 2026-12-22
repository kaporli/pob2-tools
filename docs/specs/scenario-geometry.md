# Scenario geometry and proxy clear time (#82, first PR; survival gate in the second; forks, chains, area modifiers and stat sets in the third; own area stats, support eligibility, fork angle and depth in the fourth)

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
* `Character.ot` `Pathfinding.base_speed = 37` is recorded, in units per second (docs/specs/movement.md). The route speed here stays declared.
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

## Client data, fourth PR (`catalog.skill_geometry/4`)

New schema, new pin (`PINNED_HASH_4`, `e235ab947620371250d93e73fbf23f7069836783d15d52bb88d22852c5918e17`, evidence `skill_geometry_4.json`, capture with `--schema 4`).
`/2` and `/3` and their pins are untouched and still load. Part 1 equals `/3` on every stat `/3` tracked (test `test_pinned_v4_snapshot_loads_and_extends_v3`).

* Two more stats: `support_area_of_effect_+%_final` and `support_concentrated_effect_skill_area_of_effect_+%_final` (client text "Supported Skills have N% more Area of Effect").
  Concentrated Effect (`SupportConcentratedAreaPlayer`, -50) carries the second. On a `/3` snapshot it is not tracked and is a silent no-op, so use `/4` for supports.
* `skill_types`: the type ids (`ActiveSkillType`, which holds the tokens `OR`, `AND` and `NOT`), the types of each active effect (`ActiveSkills.ActiveSkillTypes` through
  `GrantedEffects.ActiveSkill`), and per support effect `AllowedActiveSkillTypes`, `ExcludedActiveSkillTypes`, `AddedActiveSkillTypes` (lists kept in the client order),
  `SupportsGemsOnly` and `IgnoreMinionTypes`; `GrantedEffects.CannotBeSupported` per active effect (18). 9191 active and 785 support effects. No support has `SupportsGemsOnly` in this build.
* Stat descriptions read for the kinds (`Data/StatDescriptions/skill_stat_descriptions.csd`, `gem_stat_descriptions.csd`): `base_skill_area_of_effect_+%` "increased Area of Effect",
  `active_skill_area_of_effect_+%_final` and the two support stats "more Area of Effect", `active_skill_base_radius_+` "+N to radius". `active_skill_area_of_effect_radius_+%_final` has no
  description in the files read: its reading as a final percent of the radius comes from its name (model choice).
* Fork: the only client texts are `projectiles_fork` "Projectiles from Supported Skills Fork" and `number_of_additional_forks_base` "Forks an additional Time" / "Forks N additional Times".
  A modifier of the angle exists (`forking_angle_+%`) with no base angle, no projectile count per fork and no word on forks of forks. The stat table also has `chance_to_fork_extra_projectile_%`
  (random, refused above).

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
  Only part 1 of a support is read: a support's counts live in its primary stat set and the files read here give no rule for combining several of its sets. A skill with a fixed projectile count (`number_of_projectiles_override`) refuses a support's additional projectiles, because the override replaces the sum. A support with any other tracked stat (area stats are applied from the fourth PR, see below), and any random fork, chain or pierce (`projectile_randomly_fork_chain_or_pierce`, `chance_to_fork_extra_projectile_%`), is refused.
  The ceiling is `projectiles * (1 + forks) * (1 + pierce + chains)` (**model choice**: a fork adds one projectile with the same pierce and chain budget).
  Chains are 0 under `base_projectiles_cannot_chain` or `skill_cannot_chain_from_enemies` (**client** flags).
* Chain range. Declared: `chain_range_units`. Or the client's chain distance stat times (100 + `chaining_range_+%`) / 100, floored, with `client_chain_range=True`;
  the unit is the radius unit: the client text gives 4 metres for other effects and `arc_chain_distance` is 40, so 10 units per metre (**client**, #318). A skill with no distance stat takes the client default, 6 m (60 units) for a projectile skill and 4 m (40) otherwise. A projectile skill with the Chain support has no distance stat in the files read,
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
  a non-positive multiplier (a skill's own area stats are applied from the fourth PR). The rows are a scenario input: they are saved with the scenario so a replay reproduces the radius.

### Fourth PR additions (opt-in; a plain `skill_geometry` call and every earlier result are unchanged)

Marked **client**, **model choice** or **declared**.

* Skill-own area stats (`skill_geometry(..., own_area=True)`, or any `area_rows`). The skill's stat set (the selected part) and each support add, through the same multiplier as `area_rows`:
  `base_skill_area_of_effect_+%` as increased, `active_skill_area_of_effect_+%_final` and the two support stats as more (**client** descriptions, **model choice** for the arithmetic).
  `active_skill_area_of_effect_radius_+%_final` (**model choice**, no client description) multiplies the hundredths value before the last floor, and `active_skill_base_radius_+` (**client**: "+N to radius")
  is added to each base radius first:
  `floor((radius + flat) * floor(floor(100 * sqrt(multiplier)) * prod(100 + m) / 100^n) / 100)`. The same applies to the secondary and tertiary radius (**model choice**, no oracle).
  Without `own_area` and without `area_rows` the radius is the client base radius as before; a support carrying an area stat is then refused instead of ignored. Refused with `radius_units` (a declared radius is final).
  A zero stat changes nothing. Stats on a part other than the selected one are not read.
* Support eligibility (`combat/support_eligibility.py`, a `/4` snapshot). `skill_geometry(..., supports=)` on a `/4` snapshot refuses a support that cannot support the skill and names why. On a `/3`
  snapshot nothing is checked: the caller declares which supports apply, as before. Rules (**model choices**, the client gives the lists and the three tokens, not how to read them):
  a list is a postfix expression (a type pushes whether the skill has it, `OR` and `AND` combine the top two, `NOT` flips the top, the expression matches when any value left on the stack is true, an empty list is no
  condition, underflow refuses); a support is refused when its excluded list matches or its allowed list does not; the added types of accepted supports join the skill's types until nothing changes, then each support is judged on the
  final types, so order does not matter, and a support whose own added type is on its excluded list is refused (the client lists such types so two cannot stack). `CannotBeSupported` refuses every support. A support with `SupportsGemsOnly` refuses (not modeled).
  Minion types are **declared** (`minion_types`, default none): a minion skill's types are not in the files read. They count for the allowed list unless the support ignores minion types, never for the excluded list.
  Not modeled: weapon restrictions of a support, trigger or item-granted rules (see the oracle result).
* Fork angle and fork of forks (`geometry_model.Paths`, **declared**). `fork_half_angle_deg` (1 to 180, default none): a fork takes only targets within this angle of the direction the forking projectile travelled
  (the line from where it started to the fork point), exact integer test against the cosine rounded to 1e-9, boundary inclusive, no direction (start on the fork point) or a target on the spot always passes.
  Without it a fork goes in any direction, which is a model choice because the client gives no base angle. `fork_depth` (1 to 8, default 1): 1 is the merged model, a forked projectile does not fork again; above 1 each
  generation forks `forks` times at its first hit. The client text does not say whether a fork forks; no reference output exists for either, so both stay declared. The ceiling is `geometry_model.path_cap`:
  `projectiles * (1 + forks + ... + forks^depth) * (1 + pierce + chains)`, equal to `contact_cap` at depth 1, and `Hits.cap` reports it.
* Terrain and hit overlap between a projectile and its explosion: out of model, see below.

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

`combat.flasks.FlaskRecovery` (#332, a `Recovery` subclass; `Recovery` itself is unchanged) marks a recovery that includes the average Life and Mana of worn flasks and charms (`combat.flasks.recovery`);
the result then reports `recovery.flasks` and `mana_per_s`, and `not_modeled` drops "flasks". See `docs/specs/flasks.md`.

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

Out of model, with the reason:

* Terrain (walls, doors, line of sight, chaining or forking off terrain): the client files read give no terrain or map geometry for a scenario; the layout is a declared input and every target is reachable.
* Overlap between a projectile and its explosion (a target hit by both): the files read state no rule for it; each use resolves one hit list from the area or contact rule, and a target in both would need a declared double-hit rule that no source here supports.
* Movement while casting, monster behaviour, targets that act on the player while it travels (declare such hits without a source), life regeneration and recharge from client data, block, suppression, leech, flasks.
* Range-scaled radii, trigger and item-granted support rules, weapon restrictions of a support, minion skill types (declared), one stat set's use of another's constants.
* A real map clear time: the result is always a proxy.

Declared inputs: the layout, aim policy, hit delay, damage per hit, route and speed, windows, incoming workload and recovery, the pierce half width, the fork range, the fork angle and depth, the chain range of a projectile skill, the area rows, `minion_types`.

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

Fourth PR, `tests/unit/test_geometry_eligibility.py` (oracle in `docs/evidence/P07/geometry-2e216b1`, `oracle_4.json`):

| Piece | Source | Tests |
|---|---|---|
| Schema /4, pin, part 1 equals /3, support area stats, skill types | client | `test_pinned_v4_snapshot_loads_and_extends_v3`, `test_real_support_area_stats_are_in_the_v4_data`, `test_real_skill_types_decide_known_pairs` |
| Skill-own area stats (skill and supports), final radius percent, flat radius | client kinds, model arithmetic | `test_own_area_rows_by_kind`, `test_scale_radius_with_final_percent_and_flat_radius`, `test_own_area_stats_apply_only_when_asked`, `test_own_stats_join_area_rows_in_one_multiplier`, `test_support_area_stats_use_the_same_rule`, `test_support_area_stat_is_refused_rather_than_ignored`, `test_own_area_with_a_declared_radius_is_refused`, `test_secondary_and_tertiary_radii_scale_with_the_primary` |
| Support eligibility, ineligible supports refused | client lists, model expression | `test_postfix_expression_operators`, `test_expression_underflow_is_refused`, `test_allowed_and_excluded_types_decide`, `test_added_types_count_whatever_the_order`, `test_a_support_whose_added_type_is_on_its_own_excluded_list_is_refused`, `test_unsupportable_skill_and_unknown_ids_are_refused`, `test_require_names_each_refused_support`, `test_ineligible_support_is_refused_on_a_v4_snapshot`, `test_added_types_make_a_later_support_eligible_in_a_group`, `test_v3_snapshot_leaves_eligibility_to_the_caller` |
| Minion types | declared | `test_minion_types_are_declared_and_can_be_ignored`, `test_minion_types_pass_through_skill_geometry` |
| Fork angle, fork of forks | declared | `test_fork_angle_limits_the_direction_of_the_fork`, `test_fork_angle_cone_is_measured_from_the_direction_of_travel`, `test_paths_validate_angle_and_depth`, `test_forks_of_forks_need_a_declared_depth`, `test_path_cap_grows_with_depth_and_is_never_exceeded`, `test_fork_depth_without_forks_changes_nothing` |

Oracle result (PoB 0.26.0 as oracle only, details in the evidence README): eligibility, PoB's verdict on each active skill and support pair against the engine's verdict from the skill's own types:
792048 pairs (1138 active skills, 696 supports with the client data), 791712 agree. The 336 that differ all have a stated cause: 117 are item-granted supports on item-granted skills (PoB refuses them, the client files state no such rule) and 219 are on the 5 active skills whose type list in PoB's skill data is not the client's row (compared by PoB's type numbers, so alias names such as Damage and Hit are the same type); 0 differ without a cause. The engine follows the client. Real groups of one skill and supports (added types, any order, minion types declared from what PoB read): 54 of 54 groups equal (18 with added types, 1 with minion types), including Blade Eruption on Armour Breaker, which is refused because its own added type is on its excluded list. 98 were not calculable (hidden support names, other main skill). The case of supports that conflict through each other's added types has no oracle row beyond these groups. Own area stats: the 7 supports that carry an area stat (Ferocious Roar, Magnified Area, Concentrated Effect and others) on 8 skills, 37 of 37 radii equal, 18 pairs refused by the engine and not applied by PoB, 1 pair PoB did not take by name; the stats written into PoB's skill data (final radius percent, flat radius, more, increased, all four together) on the same 8 skills, 48 of 48 radii equal. The area check with modifier rows: 90 of 90 (the skill-side stats are 0 on those skills). The four stats other than
the support one have no non-zero value on a player skill, so the final radius percent, the flat radius and the skill-side more were checked by writing the stat into PoB's skill data and into a copy of the snapshot.

## Final acceptance of #82

Every line of the issue, with its test or its recorded reason. Tests are in `tests/unit/test_scenario_geometry.py` unless named.

| Issue line | Status | Test or reason |
|---|---|---|
| Dense and spread workloads from an explicit layout and a declared hit and coverage model | done | `test_presets_and_validation`, `test_area_hits_follow_overlap`, `test_dense_clears_faster_than_spread` |
| A fixed route may represent movement; movement contributes to clear time | done | `test_movement_contributes_to_clear_time` |
| Hit overlap and target caps from verified rules | done for area overlap between targets, client radius and counts (unit checked against the reference), cap formula as a model choice; projectile and explosion overlap out of model: the files read state no rule for a target hit by both | `test_area_hits_follow_overlap`, `test_contact_never_exceeds_cap`, `test_path_hits_never_exceed_the_ceiling`, `test_path_cap_grows_with_depth_and_is_never_exceeded` |
| Multi-target effects cannot hit more targets than allowed | done | `test_contact_never_exceeds_cap`, `test_path_hits_never_exceed_the_ceiling` |
| Fork, chain, pierce, forks of forks, fork angle | counts from the client, paths and range as model choices, pierce width, fork range, angle and depth declared | `tests/unit/test_geometry_paths.py`, `test_forks_of_forks_need_a_declared_depth`, `test_fork_angle_limits_the_direction_of_the_fork` |
| Radius after area modifiers, the skill's own area stats and the supports' | client stats, model arithmetic matched to the reference | `tests/unit/test_geometry_paths.py`, `test_own_area_stats_apply_only_when_asked`, `test_support_area_stats_use_the_same_rule` |
| Supports that apply decided from game data | done on a /4 snapshot (declared on /3) | `test_ineligible_support_is_refused_on_a_v4_snapshot`, `test_v3_snapshot_leaves_eligibility_to_the_caller` |
| Boss targetability windows | done, windows declared (the files read give no boss windows) | `test_invulnerable_boss_takes_no_damage_and_only_windows_count`, `test_boss_dies_across_two_windows` |
| Damage during invulnerability contributes zero | done | `test_invulnerable_boss_takes_no_damage_and_only_windows_count` |
| A build dying before completion fails | done against a declared workload | `test_dies_before_completion_fails`, `test_survives_passes` |
| Incoming damage and resource pressure as P09 specifies | done as a declared workload: there is no P09 workload or threshold spec (#132 and #89 are open) | `test_recovery_between_hits_saves_the_build`, `test_mind_over_matter_mana_is_spent_before_life_and_regenerates` |
| A scenario lacking a survival model remains proxy only; the suite cannot pass the practical gate without survival | done: without a workload `survival.modeled` and `practical_gate` are false | `test_label_and_survival_scope` |
| Not labelled actual map clear time | done | `test_label_and_survival_scope` |
| No unexplained multipliers shared across unrelated skills | done: every number comes from the skill's or support's own client stats; the one shared rule is the square root of the area multiplier, a stated model choice matched to the reference (90 of 90) | `test_scale_radius_matches_the_reference_values`, `test_scale_radius_edges` (`tests/unit/test_geometry_paths.py`) |
| Record precision limits and validate units from the reference | done: integer radius units (0.1 m), floors as stated, unit from the client description and checked 49 of 49; the chain distance unit and the route speed unit are not stated by the files read and are model choice and declared | `test_unknown_effect_and_missing_level_refused`, evidence README |
| Terrain | out of model: the files read give no terrain or map geometry for a scenario | none |
| G3M tier: sourced parameters, analytical cases, sensitivity tests, model-estimated completion and survival | done: parameters from the client or declared, analytical cases and sensitivity tests above; no empirical gameplay claim | tests above |
| Submission: handoff of each case to a command, fixture, result and hash; Python 3.10 and 3.12 | evidence README and the PR text | evidence README |
