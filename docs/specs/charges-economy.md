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
| Rage maximum formula | trunc((30 + `maximum_rage` + `maximum_rage_+_while_wielding_axe` with an axe + ...) x 2 for `maximum_rage_is_doubled` x 2 for Druidic Rage) | executable, function 0x27d5fe0 (base from a global field at 0x1cc; axe bonus getter at 0x27d61e1, doubling flag at 0x27d650a; the two doublings read as a multiplicative factor, their x2 from the stat names and the Druidic Rage popup) |
| Rage loss formula | max(0, trunc(300 x (100 + `virtual_rage_decay_speed_+%`) / 100)), 0 with `no_inherent_rage_loss` | executable, function 0x27d6f10 (base from the global field at 0x1d0) |
| Rage delay formula | max(0, trunc((4000 + `rage_loss_delay_ms_+`) x 100 / (100 + `rage_loss_delay_recovery_rate_+%`))) ms | executable, function 0x27d6b00 (base from the global field at 0x1d4) |
| Rage for per-Rage effects | trunc(Rage x max(0, (100 + `rage_effect_+%`) / 100)), 0 with Druidic Rage | executable, function 0x27bdeb0 (100.0f at 0x3bd663c) |
| Attack damage from Rage | `attack_damage_+%_final_from_rage` = the effective Rage, 0 without a maximum | executable, function 0x27be500 (registrar 0x1046f0) |
| Rage per Hit | `base_gain_x_rage_on_hit` + `gain_x_rage_on_attack_hit` (Attack) + `gain_x_rage_on_melee_hit` (Melee) | executable, function 0x27be0ea; the axe and the item-local stat from their stat texts |

The three global fields 0x1cc, 0x1d0 and 0x1d4 are consecutive and are taken as the three consecutive GameConstants rows (`BaseMaximumRage`,
`BaseRageLossPerMinute`, `BaseRageLossDelayMs`); the values come from those rows. The popup's own maximum, loss and delay are checked against
the rows when the snapshot is built; a difference fails the build.
Stats are named by Stats row; the executable refers to row + 1 (`docs/specs/client-executable.md`).

## Model

Charges (`combat.uptime.charge_state`, the #309 model, extended):

* A random-type generator (`power_frenzy_or_endurance_charge_on_kill_%`) gives each type a third of its chance. Engine choice: the client
  states no split.
* `cannot_gain_<type>_charges` keeps the type at 0.
* A support's `skill_cannot_generate_<type>_charges` (Ferocity, Potential, Rally: an implicit stat of the support's stat set, read as 1)
  drops the generators of the type whose trigger is an event of the supported skill (hit, crit, kill, stun, armour break, Parried). Hits
  taken, blocks and periodic gains stay. Engine choice: which triggers are "the skill's".
* The supports' implicit stats are now read (as 1) with their constant stats; this also gives Hollow Form and the Mirage supports their
  "cannot consume" flag in a `/4` snapshot.

Rage (`combat.rage`), with the engine choices of the module docstring:

1. Events are Poisson streams. Rage-granting Hits come at r / (1 + 0.5 r) per second for r landed hits per second (the 0.5 s gate as a
   dead time that does not extend). Hits taken are the enemy hit stream of the uptime model (an upper bound: evasion is not applied).
2. The state is read at the events that reset the delay (gains and hits taken). Between them Rage stays for the delay, then falls one
   per loss interval, the first a full interval after the delay.
3. A gain at the maximum is lost; "gain up to your maximum Rage" sets the maximum; "lose all Rage on reaching maximum" empties it on the
   gain that reaches it.
4. The count is the exact time average of that chain (a float linear system).
5. The inherent effect applies to an Attack: the weighted dps is the dps times (100 + effective Rage) / 100 averaged over the Rage count.
   Rows that read Rage ("for Every 10 Rage", "while at maximum Rage", "while not at maximum Rage") read the same count (the effective
   Rage divided by N, as the executable's per-Rage stat says); with one, Rage is one axis of the joint states, else the expected
   multiplier is applied to the weighted value (Rage is independent of the other conditions in the model).
6. Druidic Rage (keystone): its Rage regeneration per Rage spent is not modelled; with it Rage is reported and not weighted.
7. Rage is one more axis of the joint condition states (up to maximum + 1 values). With Rage rows and several charge types read at
   once the states can pass `combat.uptime.MAX_STATES` (512); the score is then refused with the reason, as for charges.

The Rage wordings ("for Every N Rage", "while at maximum Rage", "while not at maximum Rage") are read in `combat.uptime.classify` beside
the charge wordings; `combat.conditions` is unchanged.

Weapon scope: `local_gain_X_rage_on_hit` counts from Weapon 1 only, for an Attack (the off hand alternation is not modelled);
`gain_x_rage_on_hit_with_axes` needs a Melee skill and an axe in Weapon 1.

## Coverage

A stat counts as modeled when `score_uptime` reads it as a number that changes the score for the builds it applies to
(`combat.charge_economy.claims`). Charges change the score through the rows that read the count and through a consuming skill, since
they have no effect of their own.

* modeled: maxima, durations, additional charge chances, periodic gains, generators on the skill's hits, crits and kills (kills from
  `Scenario.kill_rate` or `derive_kills`) and on hits taken, the random-type generator, cannot gain, cannot generate, and the Rage stats.
  A kill generator is modeled here where the recovery on kill of #354 is partial: `score_uptime` can derive the kill rate from the
  build's dps and the monster life (`derive_kills`), the leech path of the plain score cannot.
* partial: generators on blocks, stuns, armour break, enemy blocks, kills of Shocked enemies and corpses (the event rate is a declared
  scenario input); the Parried consumers (Parried uptime assumed 1 unless declared); skip and cannot consume (read only for a skill that
  consumes charges); the item-local Rage on Hit (Weapon 1 only); a charge stat of a support the hit model does not read (Ferocity,
  Potential, Rally, Charge Profusion, Guatelitzi's Ablation: it reaches the uptime score only as a declared `Scenario.supports` entry); a survival row with a Rage condition (the uptime score weights the dps,
  not the survival).

## Not modelled, with the search

| Item | Why | Searched |
|---|---|---|
| Rage gain, loss application, the 0.5 s gate | applied by the server; the rules come from the stat texts and the popup | exe: `gain_x_rage_when_hit`, `lose_all_rage_on_reaching_maximum_rage`, `gain_max_rage_on_rage_gain_from_hit_%_chance`, `gain_x_rage_on_hit_with_axes`, `local_gain_X_rage_on_hit`, `support_rage_gain_rage_on_melee_hit_cooldown_ms`: no `mov edx, <row + 1>` getter in `.text`; GameConstants has no gate row |
| Random charge type split | engine choice, 1/3 each | exe: `power_frenzy_or_endurance_charge_on_kill_%` (index 3748) has 19 immediate hits, none a getter (field offsets); dump: no table lists type weights |
| `cannot_gain_*`, `skill_cannot_generate_*` | applied by the server; read from the stat texts | exe: no getter for `cannot_gain_power_charges` or `skill_cannot_generate_frenzy_charges` |
| Charge expiry reading | the popup says a gain refreshes the type's charges, the "shared" reading; the #309 default stays "independent" so that no existing opt-in result moves | KeywordPopups `Charges` |
| "Gain up to maximum charges on gain", "lose all charges on reaching maximum" | no closed form under the default independent expiry | left missing |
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
