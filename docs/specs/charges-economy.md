# Charges and resource economy (#363)

Opt-in. `ClientScorer.score_uptime` with a `catalog.charge_sources/4` snapshot (`uptime=`). The default score, its digest and the
`/2` and `/3` snapshots are unchanged. Code: `catalog/charge_sources.py` (`/4`), `combat/uptime.py` (charge rules, Rage wordings),
`combat/rage.py` (Rage), `combat/charge_economy.py` (coverage claims), `evaluation/client_score.py` (`score_uptime`). Tests:
`tests/unit/test_charges_economy.py`. Checks: `scripts/check_charges_economy.py` (real client), `scripts/check_rage_pob.py` (PoB
oracle). Evidence: `docs/evidence/CHARGES-ECONOMY/`. The charge uptime model itself is `docs/specs/condition-uptime.md` (#309).

## What the client states

| Rule | Value | Source |
|---|---|---|
| Charges have no inherent effect | "They do not grant any inherent benefits, but can be consumed" | KeywordPopups `Charges` |
| Charge duration | 15 s, "refreshing whenever you gain another charge of the same type" | KeywordPopups `Charges` (read since #318) |
| Rage maximum | 30 | GameConstants `BaseMaximumRage` |
| Rage loss | 300 per minute (one Rage every 0.2 s) | GameConstants `BaseRageLossPerMinute` |
| Rage loss delay | 4000 ms after gaining Rage or taking damage | GameConstants `BaseRageLossDelayMs`, KeywordPopups `Rage` |
| Rage effect | 1% more Attack damage per Rage | KeywordPopups `Rage` |
| Rage gain gate | one Hit every 0.5 s can grant Rage | KeywordPopups `Rage` |
| Rage maximum formula | trunc((30 + `maximum_rage` + `natures_sustenance_additional_maximum_rage` + `maximum_rage_+_while_wielding_axe` with an axe in either hand + `maximum_rage_+_while_shapeshifted` + `max_rage_+_if_glory_skill_used_in_last_20_seconds` + ...) x 2 for `maximum_rage_is_doubled` (a yes or no, however many sources) x 2 for Druidic Rage) | executable, function 0x27d5fe0 (base from a global field at 0x1cc; axe bonus getter at 0x27d61e1, doubling flag at 0x27d650a; the two doublings read as a multiplicative factor, their x2 from the stat names and the Druidic Rage popup) |
| Rage loss formula | max(0, trunc(300 x (100 + `virtual_rage_decay_speed_+%`) / 100)), 0 with `no_inherent_rage_loss` | executable, function 0x27d6f10 (base from the global field at 0x1d0) |
| Rage delay formula | max(0, trunc((4000 + `rage_loss_delay_ms_+`) x 100 / (100 + `rage_loss_delay_recovery_rate_+%`))) ms | executable, function 0x27d6b00 (base from the global field at 0x1d4) |
| Rage for per-Rage effects | trunc(Rage x max(0, ((`rage_effect_+%` + Buried Blades x `rage_effect_+%_per_blade_pillar_in_presence`) x max(0, (100 + `master_at_arms_restraint_rage_effect_+%_final`) / 100) + 100) / 100)) in 32 bit floats, 0 with Druidic Rage; the new client has one more factor (client-build-rules.md) | executable, function 0x27bdeb0 (100.0f at 0x3bd663c) |
| Rage regeneration per minute (#388) | max(0, `base_rage_regeneration_per_minute` + `gain_x_rage_per_minute_while_sprinting` while sprinting + trunc(Rage spent Recently x 0.25 x 60) with Druidic Rage + trunc(`base_rage_regeneration_rate_per_minute_%` / 100 x maximum)) | executable, functions 0x27d6680 and 0x27d6920; times (100 + Mana regeneration rate) / 100 with `mana_regeneration_rate_modifiers_apply_to_rage_regeneration` (0x27d6610); the parts from Mana and Life regeneration are not read |
| Rage cost of a use (#388) | v = trunc(support cost multiplier x (own cost + `natures_sustenance_added_rage_cost`)); round half away(v x 100 / (100 + cost efficiency + `base_rage_cost_efficiency_+%`)) | executable, functions 0x27d0460 and 0x27d3550; a skill with a Rage cost of its own is refused by the replay |
| Attack damage from Rage | `attack_damage_+%_final_from_rage` = the effective Rage, 0 without a maximum | executable, function 0x27be500 (registrar 0x1046f0) |
| Rage per Hit | `base_gain_x_rage_on_hit` + `gain_x_rage_on_attack_hit` (Attack) + `gain_x_rage_on_melee_hit` (Melee) | executable, function 0x27be0ea; the axe and the item-local stat from their stat texts |

The three global fields 0x1cc, 0x1d0 and 0x1d4 are consecutive and are taken as the three consecutive GameConstants rows (`BaseMaximumRage`,
`BaseRageLossPerMinute`, `BaseRageLossDelayMs`); the values come from those rows. The popup's own maximum, loss and delay are checked against
the rows when the snapshot is built; a difference fails the build.
Stats are named by Stats row; the executable refers to row + 1 (`docs/specs/client-executable.md`).

## Model

Charges (`combat.uptime.charge_state`, the #309 model, extended):

* Expiry: the KeywordPopups `Charges` text says charges last 15 s "refreshing whenever you gain another charge of the same type". That is
  the "shared" reading (a gain refreshes every charge of the type), the default of `combat.uptime.Scenario` from this PR on; the
  "independent" reading stays selectable. Opt-in uptime results move with it; the default score does not.
* A random-type generator (`power_frenzy_or_endurance_charge_on_kill_%`) gives each type a third of its chance. Engine choice: the client
  states no split. Each kill gives at most one charge; kills are a Poisson stream, and by its splitting property the three per-type
  streams are independent Poisson streams of a third each, so the per-type model is exact for that reading.
* `cannot_gain_<type>_charges` keeps the type at 0 and removes its generators and gain streams, so "if you've gained a <type> Charge
  Recently" and the consume chain of a consuming skill see no gain either.
* A support's `skill_cannot_generate_<type>_charges` (Ferocity, Potential, Rally: an implicit stat of the support's stat set, read as 1)
  drops the generators of the type whose trigger is an event of the supported skill (hit, crit, kill, stun, armour break, Parried). Hits
  taken, blocks and periodic gains stay. Engine choice: which triggers are "the skill's".
* The supports' implicit stats are now read (as 1) with their constant stats; this also gives Hollow Form and the Mirage supports their
  "cannot consume" flag in a `/4` snapshot.

Rage (`combat.rage`), with the engine choices of the module docstring:

1. Hits dealt and hits taken are Poisson streams (the skill's landed hits; the enemy's hits, an upper bound since evasion is not
   applied). After a Rage gain no Hit, dealt or taken, grants Rage for the 0.5 s gate: the gap between two gains is 0.5 s plus an
   exponential wait (a dead time that does not extend). A hit taken resets the loss delay whether or not it grants Rage.
2. The state is read at the gains. Within a gap the delay restarts at each hit taken; after each restart Rage stays for the delay, then
   falls one per loss interval, the first a full interval after the delay. The losses of a gap and the time spent at each loss count are
   in closed form (the age of the delay at the end of the gate, then exponential stretches). When the delay plus one interval is shorter
   than the gate (over 87% faster start of the loss), losses within the gate are not counted and the report says so.
3. A gain at the maximum is lost; "gain up to your maximum Rage" sets the maximum, only on a Hit that grants Rage ("if you would gain
   Rage on Hit"); "lose all Rage on reaching maximum" empties it on the gain that reaches it.
4. Under choices 1 to 3 the count is the time average over the gaps of the chain over the gains, solved as a float linear system.
   Checked against a Monte Carlo simulation of the same rules, six cases, every probability within 0.002
   (`scripts/check_rage_simulation.py`, `docs/evidence/CHARGES-ECONOMY/rage-simulation.json`).
5. The inherent effect applies to an Attack: the weighted dps is the dps times (100 + effective Rage) / 100 averaged over the Rage count.
   Rows that read Rage ("for Every 10 Rage", "while at maximum Rage", "while not at maximum Rage") read the same count (the effective
   Rage divided by N, as the executable's per-Rage stat says); with one, Rage is one axis of the joint states, else the expected
   multiplier is applied to the weighted value (Rage is independent of the other conditions in the model).
6. A skill that consumes charges (`Build.charges`) gets the expected Rage multiplier on its weighted dps, Rage from the landed hits of
   its stationary uses; Rage rows keep their declared value on that path, as its other conditions do.
7. A Rage count declared in the scenario (`Scenario.counts["rage"]`, #357) replaces the derived one.
8. Druidic Rage (keystone): Rage has no effect with it, so Rage is reported and not weighted. Its regeneration reads the declared count
   `Scenario.counts["rage_spent"]` (Rage spent Recently).
9. Rage is one more axis of the joint condition states (up to maximum + 1 values). With Rage rows and several charge types read at
   once the states can pass `combat.uptime.MAX_STATES` (512); the score is then refused with the reason, as for charges.
10. Regeneration (#388) is a lower bound: it lowers the loss per minute, at least 0. When it is above the loss and no use costs Rage, Rage sits
    at the maximum (unless reaching the maximum empties it). What it would add while the loss is paused is left out, and a regeneration
    up to the loss gives no Rage without another source. The client text does not say whether regenerating Rage pauses the loss.
11. "while Shapeshifted" holds for a Shapeshift skill or when declared with uptime 1; the Glory and Sprinting states only when declared with
    uptime 1. An uptime between 0 and 1 is refused when a stat of the build reads the state. Buried Blades in the Presence are the declared
    count `Scenario.counts["buried_blades"]`.
12. With a Rage cost (`natures_sustenance_added_rage_cost`) the count is a chain over the uses, started empty: a use pays, its Hits grant
    Rage, then the regeneration minus the full loss of one use interval is added. The loss is never paused and Rage on being hit is left
    out, so the count stays a lower bound. The count is the Rage left after paying. `uses_paid` is the share of the uses Rage pays for; the
    weighted dps is not reduced by it. Furious Wellspring alone (133 Rage a minute, maximum 37, 5 per use): x1.01 and 44% of the uses at
    one use a second, x1.32 and all uses at 0.4 a second.
13. The Mana regeneration rate that scales the Rage regeneration is the sum of the unconditional increases. A conditional one counts only
    when it is a reduction. A reduction per charge, Spirit or other count leaves the regeneration out.

The Rage wordings are read by `combat.uptime.classify_rage`, which `score_uptime` asks before `classify` when the snapshot has the Rage
rules; without them (a `/2` or `/3` snapshot) a Rage wording stays the declared count of #357. `combat.conditions` is unchanged.

Weapon scope (partial in the coverage): `local_gain_X_rage_on_hit` counts from Weapon 1 only, for an Attack (the off hand alternation is
not modelled); `gain_x_rage_on_hit_with_axes` needs a Melee skill and an axe in Weapon 1. `maximum_rage_+_while_wielding_axe` needs an axe in either
hand (function 0x27d5fe0). `rage_decay_speed_+%` reaches the loss through `virtual_rage_decay_speed_+%` = `rage_decay_speed_+%` + trunc(Tribute / 10) x
`rage_decay_speed_+%_per_10_tribute` (executable, registrar 0x10c7a0, function 0x27d6e00).

## Coverage

A stat counts as modeled when `score_uptime` reads it as a number that changes the score for the builds it applies to
(`combat.charge_economy.claims`). Charges change the score through the rows that read the count and through a consuming skill, since
they have no effect of their own.

* modeled: maxima, durations, additional charge chances, periodic gains, generators on the skill's hits and crits and
  on hits taken, cannot gain, cannot generate, and the Rage stats.
* partial: generators on kill and the random-type generator (they need a declared `Scenario.kill_rate` or `derive_kills`, as the recovery
  on kill of #354 needs a declared kill rate); Rage on Attack Hit, Rage on Melee Hit and the generators on Melee or Bow crits (one skill kind); generators on blocks, stuns, armour break, enemy blocks, kills of Shocked enemies and corpses (the event rate is a declared
  scenario input); the Parried consumers (Parried uptime assumed 1 unless declared); skip and cannot consume (read only for a skill that
  consumes charges); the item-local Rage on Hit, the axe Rage on Hit and the axe maximum (Weapon 1 only); a charge stat of a support the hit model does not read (Ferocity,
  Potential, Rally, Charge Profusion, Guatelitzi's Ablation: it reaches the uptime score only as a declared `Scenario.supports` entry); a survival row with a Rage condition (the uptime score weights the dps,
  not the survival).

## Not modelled, with the search

The `.text` scans: `scripts/exe_stat_loads.py`, results in `docs/evidence/CHARGES-ECONOMY/exe-stat-loads.json`.

| Item | Why | Searched |
|---|---|---|
| Rage gain, loss application, the 0.5 s gate | applied by the server; the rules come from the stat texts and the popup | exe: `gain_x_rage_when_hit`, `lose_all_rage_on_reaching_maximum_rage`, `gain_max_rage_on_rage_gain_from_hit_%_chance`, `gain_x_rage_on_hit_with_axes`, `local_gain_X_rage_on_hit`, `support_rage_gain_rage_on_melee_hit_cooldown_ms`: no `mov edx, <row + 1>` getter in `.text`; GameConstants has no gate row |
| Random charge type split | engine choice, 1/3 each | exe: `power_frenzy_or_endurance_charge_on_kill_%` (index 3748) has 19 immediate hits, none a getter (field offsets); dump: no table lists type weights |
| `cannot_gain_*`, `skill_cannot_generate_*` | applied by the server; read from the stat texts | exe: no getter load for the power and frenzy `cannot_gain_*` (the seven `mov edx, 5000` are other calls with the constant 5000) or for the three `skill_cannot_generate_*` |
| `base_cannot_gain_endurance_charges`, `cannot_gain_endurance_charges_while_have_onslaught` | not read: `cannot_gain_endurance_charges` is derived from these two and `currently_has_onslaught` (registrar 0xf0500, function 0x277d240, which tests the base flag first); no node, mod or support in the coverage collection carries any of the three | exe as stated; coverage collection of build 27491293 |
| "Gain up to maximum charges on gain", "lose all charges on reaching maximum" | not read: they need a per-event chain over the charge count, left for a later change | left missing |
| Life or Mana on consuming charges | needs the consumption rate; only Flicker Strike consumes charges in the engine | left missing |
| Added damage per charge, movement speed per charge | the stat lexicon has no consumer for those rows (hit model, movement not scored) | left missing |
| Glory | gains are monster Power per Glorious action, 2 per second lost after 15 s without a gain (KeywordPopups `Glory`); needs each Glory skill's own generation and a second skill in the rotation | GameConstants: no Glory row |
| Combo | 6000 ms decay delay (GameConstants `BaseComboStacksDecayDelayMs`); Strike skills only, skill-scoped | |
| Elemental Infusions | maximum 3, 20000 ms (GameConstants `BaseMaximumInfusionCount`, `BaseInfusionDurationMs`), remnants 12000 ms; consumed by named skills, skill-scoped | |
| Remnants | pickup range and effect need the route geometry | |
| Parry | 2000 ms, 50% more damage taken (GameConstants `ParryBaseDurationMS`, `ParryBaseDamageTakenPluspercentFinalMagnitude`); a skill of the block family | |
| Skill stats (requires N charges, charges per action) | skill-scoped: `score_uptime` reads nodes, worn mods, soul cores and support stat sets | |

## Checks

* `scripts/check_rage_pob.py`: maximum Rage, effective Rage and the dps ratio at a configured Rage against PoB 0.26.0 (8 of 8 rows
  agree; PoB has the client's maximum and effect, its loss numbers are older than the client's and are not compared).
* `scripts/check_charges_economy.py`: a Monk with Mace Strike on the real client; each Rage and charge row moves the weighted dps the way
  the client rule says.
