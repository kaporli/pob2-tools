# Condition uptime from the build's own sources (#309, opt-in)

Conditions of modifier rows (charges, "recently", "while on Full Life", Herald) are yes or no inputs of the hit model. With the
opt-in `ClientScorer.score_uptime(build, enemy, scenario)` each one gets an uptime from what the build has, and the score is
the time average over the condition states. Nothing in the hit model, the defences or `Score` changes: default results and
pinned digests are the same. Parent #80, #89, #23. What remains is at the end.

## What is client data

| Item | Source |
|---|---|
| Base maximum of each charge type (3) | `max_<type>_charges` in `Metadata/Characters/Character.ot` |
| "Recently" is four seconds | ClientStrings `TutorialPanelGlossaryContent80`: 'a keyword which is short for "within the last four seconds"' (parsed, not typed in) |
| "in the past N seconds" | N from the condition wording itself |
| Generator, maximum, "additional charge" and duration stats | `Stats` table (each id must exist), English text from `stat_descriptions.csd` kept in the snapshot |
| Which stats the build has | the raw stat ids and values of its nodes and worn item mods (`combat.mana_model.raw_stats`), not the lexicon rows |

Snapshot: `catalog/charge_sources.py`, schema `catalog.charge_sources/2`, Steam build 27491293, digest
`284ae8dc4e6c197bb701c0551b3a7973bb839ad60155024fb3a5a6c59815edb1` (same on Python 3.10 and 3.12). Pass it as
`from_client(..., hashes={..., "uptime": DIGEST})` or `ClientScorer(..., uptime=snapshot)`. The pins gain an `uptime` entry only then.

Generators read (22 ids in the first version, 31 now with the added triggers below; each is a trigger with a chance or an "always"): on Hit (`add_<type>_charge_on_skill_hit_%`,
`add_power_charge_on_hit_%`), on Critical Hit (`add_<type>_charge_on_critical_strike`, `add_power_charge_on_critical_strike_%`,
`chance_to_gain_endurance_charge_on_crit_%`), on Melee Critical Hit (same pattern, Melee skills only), on kill
(`add_<type>_charge_on_kill`, `add_frenzy_charge_on_kill_%_chance`, `add_power_charge_on_kill_%_chance`,
`endurance_charge_on_kill_%`), when Hit (`chance_to_gain_endurance_charge_when_hit_%`), on Block
(`power_charge_on_block_%_chance`), on Stun (`chance_to_gain_power_charge_on_stun_%`). `chance_to_gain_1_more_<type>_charge_%` raises
charges per gain to 1 + chance. `max_<type>_charges` adds to the maximum. `<type>_charge_duration_+%`,
`base_frenzy_charge_duration_+%`, `charge_duration_+%` and `base_charge_duration_+%` add to the duration (same type and all types, one sum).
The classification of each stat (type, trigger) is engine vocabulary read off the stat text; a stat with no English text (`add_<type>_charge_on_kill`, `add_<type>_charge_on_melee_critical_strike` for two types, and so on) is classified by id only and flagged `classified_by_id` in the snapshot.

## What is declared (`combat.uptime.Scenario`), each labelled "declared" in the report

* `duration_s`: the base charge duration, optional. The client states 15 seconds (KeywordPopups `Charges`, #318; not in Character.ot,
  GameConstants, the BuffTemplates rows or the stat descriptions). Omitted, a `catalog.charge_sources/3` snapshot's value is used (labelled
  "base (client)"); a value given here overrides it ("base (declared)"). A `/2` snapshot has none, so the scenario must declare it.
* `kill_rate` (kills per second): not in the build. Without it kill generators give nothing.
* `events`: other event rates (`hit_taken`, `block`, `stun`, `consume_<type>`).
* `sources`: generators the build holds that are not read from nodes or items (a support, a skill, a unique effect):
  `(charge type, trigger, chance percent, label)`.
* Flask and charm wordings (#332, `docs/specs/flasks.md`): "during any Flask Effect", "during any Life or Mana Flask Effect" and "while you have an
  active Charm" are boolean conditions that take their uptime from `combat.flasks.uptime_inputs` (through `declared`; without it 0, "no source");
  "if you've used a Flask, Life Flask or Mana Flask in the past N seconds" is a Poisson use event (`use_flask`, `use_life_flask`, `use_mana_flask`).
* `declared`: `{condition wording: (uptime, label)}` replaces a computed uptime (matched without regard to case, as stat id words and
  the game's wording differ in case). `charges`: a fixed count per type.
* `expiry`: "independent" or "shared" (below). `hits_per_use`. `enemy_hits`.

Hit rate, hit chance, crit chance and the use rate come from the timed replay and the hit model of the same score: events per second of
a Hit trigger = use rate x hits per use x hit chance; of a Critical Hit trigger = that x crit chance.

## Model choices (for #135)

1. **Expected value, not scaled modifiers.** The weighted score is the probability-weighted mean of the unchanged scorer's dps over the
   joint state of the conditions (each state scored with its conditions and counts). Scaling a modifier by its uptime would differ
   because buckets multiply. At most 512 states; more is refused with the reason (declare some conditions).
2. **Independence.** Conditions are independent, except all charge conditions of one type, which are functions of one charge count.
   This is wrong where conditions share a cause: "crit recently" and Power Charges from crits both follow the same crits, and
   "hit recently" and "full life" both follow the enemy's hits. The mixture then over- or under-weights the joint states.
3. **Charge count.** Gains are a Poisson stream, charges per second = events per second x chance x (1 + additional charge chance).
   * "independent": each charge lasts the duration alone; the count is Poisson(rate x duration) capped at the maximum (a floor at the
     cap, as a gain at the cap would refresh the oldest charge). The count itself stays a Poisson mean, so with an
     additional-charge chance (gains of 1 or 2) it ignores overdispersion.
   * "shared": a gain refreshes all; P(k) = q^k (1 - q) for k below the maximum, P(max) = q^max, q = 1 - exp(-events x duration).
   The client states "shared" (see below); it is the default since #363. The additional-charge chance adds one charge per event with its chance.
   #363: the KeywordPopups `Charges` text says charges last 15 s "refreshing whenever you gain another charge of the same type", the
   "shared" reading, which is the default from #363 on (the opt-in uptime results move; the default score does not). "independent" stays
   selectable. See `docs/specs/charges-economy.md`, which also covers Rage, the random-type generator, cannot gain and the supports'
   cannot generate (a `catalog.charge_sources/4` snapshot).
4. **Recently.** The window is 4 s (client glossary text, reported as `window_source`) or the N of "in the past N seconds". Hits and crits
   of the skill are independent trials at the use rate, not a Poisson stream: uptime = 1 - (1 - p)^n, n = hits in the window, p = hit chance
   (or hit chance x crit chance). Example: 2 hits a second at 30 percent crit, 4 seconds: "haven't crit" is 0.7^8 = 0.058, not e^-2.4 = 0.091.
   The same holds for "gained a charge recently": trial generators multiply their misses. Kills, enemy hits and declared events have no trial
   structure and are Poisson (1 - exp(-r x window)). "If you haven't ..." and "if you've not ..." are the complement. Events read: critical hit, hit, kill, been hit, blocked, used a skill, consumed
   or gained a Power, Frenzy or Endurance Charge.
5. **Full Life.** Floor derived from the enemy profile: full until the first enemy hit, (1 / hit rate) / window, capped at 1, with no
   recovery between hits. No enemy hits (or `enemy_hits=False`): 1. Declarable.
6. **Herald.** A Herald is a separate skill the build does not list, so there is no source: 0 unless declared (for example 1 for a
   reserved Herald).
7. **No source, zero uptime.** A condition the build and the scenario give no event for has uptime 0, basis "no source".
8. **Conditions the model does not read** keep what the build declares (`Build.conditions`) and are listed in `not_modelled`. Enemy states,
   movement, gear, skill types, Low Life and counts of pools are read since #343: `condition-derivations.md`.
9. **Counted rows** ("per Frenzy Charge") use the count of the state. The wording is matched verbatim, so both the game's
   ("per Frenzy Charge") and a v3 support's stat id words ("per frenzy charge") are tried; one no row asks for adds no states.

## Result

`UptimeScore`: `community` (the `Score` of the build as declared: charges assumed by the accepted method or conditions declared, as
before), `weighted_dps`, `conditions` (one per condition: uptime, basis `sources` / `declared` / `no source`, and what it came from:
event, window, rate and its basis, label), `charges` (per type read: maximum with parts, duration with parts, generators with their
events per second and rate basis, distribution, average, at least one, at maximum), `not_modelled`, `reasons`, `states`.
`as_dict()` is the report. Refused (no weighted value, reason given): a build with a `ChargeMethod`, a refused community score, too many states, a condition state the scorer does not score, a declared uptime for a counted wording (declare `Scenario.charges` instead).

## Oracle

PoB 0.26.0 at 2e216b1 (oracle only; `scripts/check_condition_uptime_pob.py`, `docs/evidence/P09-UPTIME/`). PoB computes the maximum and the
duration of each charge type, not an uptime. Engine and PoB agree on 30 of 30 rows (10 item variants x 3 types): maxima equal;
duration equal after PoB's rounding down to whole seconds (the engine keeps the fraction). PoB's base duration (15 s) is given to the engine
as the declared base, so this checks how the increases compose (same type and all types add), not the base. The charge distribution,
recently uptimes, Full Life and the mixture have no PoB counterpart: `tests/unit/test_condition_uptime.py` states their expected values.

## Generators from supports, soul cores, mods and periodic stats (follow-up)

Read from the client into the snapshot (`catalog.charge_sources/2`) and from the build:

* **Supports**: the constant stats of the stat set of each support (`GrantedEffects` to `GrantedEffectStatSets`), kept when they are one
  of the stats of this module. Found in this client: Charge Profusion I and II (`chance_to_gain_1_more_charge_%` 30), Perpetual Charge
  (`charge_skip_consume_chance_%` 25), Guatelitzi's Ablation (`supported_offerings_grant_you_a_powercharge_every_x_ms` 4000), Frenzied
  Riposte (`consume_parry_debuff_on_hit_to_gain_X_frenzy_charges` 1). The hit model's damage catalog refuses a support it does not read
  ("unresolved support"), so such a support cannot be in `Build.supports`: name it in `Scenario.supports` and its stats are read all the same.
* **Mods**: worn mods are read from the gear index as before (it holds item-domain mods, unique ones included: `GreentuskUnique` is in
  it). The snapshot also holds Mods to Stats (117 mods carry one of these stats, values as [min, max]) and is the fallback for a mod id the
  gear index lacks.
* **Soul cores**: `SoulCoreStats` by base item id (9 carry one of these stats). Socketed ones are listed on the item,
  `{"slot", "base_id", "mods", "soul_cores": [base item ids]}`. The bonded stats are not read.
* **Periodic**: `*_gain_{power,frenzy,endurance}_charge_every_x_ms` (the value is the period in ms): a regular stream, one charge per period, no
  randomness. Uptime of "gained a charge recently" for a window w is min(1, w / period) (a random phase).
* **Added triggers**: endurance on block, frenzy when Hit, power when Hit, endurance on bow crit (Bow weapon only), endurance on armour break,
  frenzy on enemy block, power on killing a shocked enemy, frenzy on consuming a corpse. Block, when Hit, armour break, enemy block,
  killing a shocked enemy and corpses have no source in the build: declare `Scenario.events` (per second), else zero.
* **Skip consume** (`base_<type>_charge_skip_consume_chance_%`, `<type>_charge_skip_consume_chance_%`, `charge_skip_consume_chance_%` for all types; sums, at most
  100) and `cannot_consume_power_frenzy_endurance_charges` (nothing is consumed): used by a skill that consumes charges.
* **Scenario.stats**: any raw stat of the build the sources above do not give, `(stat id, value, label)`, labelled "declared".

### Greentusk on Master at Arms, from client data

"Master at Arms" is the Duelist ascendancy start node and has no stats. "Greentusk" is the unique mod `GreentuskUnique`
(`local_unique_greentusk`): "Engage applies Parried on Hit while in Off-hand; Hits do not remove the Parried Debuff while in your Main Hand;
All Hits count as Consuming the Parried Debuff while in your Main Hand". The soul core "Legacy of Greentusk" is only `parry_duration_ms_+`
and parry area. What grants the charges is the support **Frenzied Riposte** (`SupportFrenziedRipostePlayer`): "Consumes Parried on Hit to
grant 1 Frenzy Charge". Greentusk makes every hit consume Parried, so every hit on a Parried enemy grants a Frenzy Charge: the generator
`consume_parry_debuff_on_hit_to_gain_X_frenzy_charges` (value = charges per event) is a `consume_parried` trigger, enabled at the hit stream
by `local_unique_greentusk` (or `virtual_hits_count_as_consuming_parry`), times `Scenario.parried_uptime` (declared, default 1: Engage keeps
the target Parried). Without the enabler the trigger needs a declared event rate. With the real client and a Flicker Strike weapon
(0.70 hits a second, 15 s duration) the frenzy count averages 2.9998 of 3 and sits at the maximum 99.99 percent of the time
(`docs/evidence/P09-UPTIME/greentusk-frenzied-riposte.json`). The off-hand and main-hand swap of Master at Arms is not modelled.

## Charge-consuming skills (Flicker Strike)

`score_uptime` on a build with a `ChargeMethod` (the community method: n charges assumed on every use) models what a use actually gets:

1. The skill is scored with `ChargeMethod(n)` for n = 0..maximum: that gives uses per second, damage of a use and strikes at each count.
2. The count at the start of a use is a Markov chain over 0..maximum (`combat.uptime.consume_chain`), solved exactly (the rows as fractions,
   Gaussian elimination: a nearly absorbing chain is solved, not iterated; a chain with several closed classes raises). A use removes
   every charge, except that with the skip chance it keeps them all (all or nothing). Then the generators add charges over the use: hit and crit triggers one
   trial per strike (binomial; the number of strikes is 1 + 2n for Flicker Strike), periodic generators whole periods plus the fraction
   of one, time triggers (kills and declared events) Poisson over the use time. Each gain event adds one more charge with the additional-charge
   chance per event. The count is capped at the maximum. The crit chance, and so the crit generators, is taken at each count
   (a per charge crit row changes it).
3. Ageing: a kept charge survives a use of T seconds with chance max(0, 1 - T / duration); a generated one with chance min(1, duration / T).
4. The weighted dps is total damage over total time in the stationary distribution: sum(pi_k x damage_k) / sum(pi_k x T_k), with the real use time
   T_k of count k. `charges_per_use` is the mean count at the start of a use.
4a. Skip consume, from the client text of `charge_skip_consume_chance_%`: "Skills have {0}% chance to not remove Charges but still count as
   consuming them" (the Power form says "Power Charges"). The plural and "still count as consuming" make it per use, all or nothing, and the use still
   gets the charge effect; the chance is the sum of the type's and the all-type stats, at most 100.
4b. `cannot_consume_power_frenzy_endurance_charges` ("Cannot Consume Charges"): the skill gets none of the consumption effect, so its dps is the
   count 0 one, while the charges still build up (`charges_held`; `charges_per_use` is 0). A declared count (`Scenario.charges`) is used as the count of
   every use.
5. Result in `UptimeScore.consuming`: charges per use, the distribution, uses per second, damage per use, the community dps (n assumed) and the weighted dps
   side by side, and the table by count (strikes, uses per second, damage, dps). Other conditions keep the build's declared values (no mixture on top).
   The community method is unchanged.

Model choices added (for #135): 10. the chain above (consumption per use, generation over the use, no carry of the partial use); 11. strike-level
trials for hit and crit triggers, Poisson for the rest, periodic regular; 12. a gain event can add one extra charge, per event (compound Poisson for
the non-consuming count, per event in the chain); 13. kept charges age by the whole use time, generated ones by none up to the duration; 14. the hit model
refuses unlisted supports, so generator supports are named in `Scenario.supports`; they are listed in the result as declared and not checked (the build
lists only the supports the hit model reads, so their sockets and tags are unknown); 15. Greentusk-type enablers fire at the hit stream times the Parried
share (default 1, reported as "assumed default"; `parried_uptime` declares it) and count on the Weapon 1 slot only ("while in your Main Hand"); 16. streams of
a trigger are independent of each other; 17. ChargeMethod labels are not interpreted; 18. skip consume is per use, all or nothing (client text); 19.
cannot consume means no charge effect for the skill, charges still accumulate; 20. a declared charge count overrides the steady state under a consuming
skill; 21. a mod id or soul core the indexes lack is reported as a reason, never skipped; the `uptime` snapshot is schema checked.

### Oracle (follow-up)

PoB generates no charges, so the check is the limit where generation is certain (`scripts/check_consuming_uptime_pob.py`, saved
`docs/evidence/P09-CHARGES/pob-oracle.json`, 4 builds x 3 variants): no generator equals PoB at 0 charges, a charge on every strike with the base maximum 3 equals PoB at
3, and with two more maximum charges equals PoB at 5. 12 of 12 rows (`docs/evidence/P09-UPTIME/flicker-rows.json`). Partial generation, skip consume and ageing have no PoB
counterpart: `tests/unit/test_charge_generators.py` states their values (for example, with nothing kept and a Poisson(0.5) generation the chain is the truncated
Poisson [e^-0.5, 0.5 e^-0.5, 0.125 e^-0.5, rest]).

## Not done

* Conditions other than the consumed charge under a consuming skill (they keep their declared values).
* Weapon swap and Engage of Master at Arms; Parried uptime beyond the declared share.
* Reservation of a Herald, life regeneration and leech for Full Life, evasion for "when Hit" events.
* Bonded soul core stats, conduits (charges given to allies), "gain maximum charges" and "lose all charges" stats, and stats with "charge" that the lists do not name.
* Skills (active) that grant charges through their own stat sets (only supports are read).
* The charge duration base, if the client holds it somewhere not searched (declared for now).
