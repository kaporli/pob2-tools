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

Snapshot: `catalog/charge_sources.py`, schema `catalog.charge_sources/1`, Steam build 27491293, digest
`74508bfc94a554389629985bec52ed2f4250ecca5978673a1a3dfa8c3150adcc` (same on Python 3.10 and 3.12). Pass it as
`from_client(..., hashes={..., "uptime": DIGEST})` or `ClientScorer(..., uptime=snapshot)`. The pins gain an `uptime` entry only then.

Generators read (22 ids; each is a trigger with a chance or an "always"): on Hit (`add_<type>_charge_on_skill_hit_%`,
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
  GameConstants, the BuffTemplates rows or the stat descriptions). Omitted, a `catalog.charge_sources/2` snapshot's value is used (labelled
  "base (client)"); a value given here overrides it ("base (declared)"). A `/1` snapshot has none, so the scenario must declare it.
* `kill_rate` (kills per second): not in the build. Without it kill generators give nothing.
* `events`: other event rates (`hit_taken`, `block`, `stun`, `consume_<type>`).
* `sources`: generators the build holds that are not read from nodes or items (a support, a skill, a unique effect):
  `(charge type, trigger, chance percent, label)`.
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
   The client does not say which; "independent" is the default. In "shared" the additional-charge chance is not applied to the count.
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
8. **Conditions the model does not read** (enemy states, movement, a count of something else) keep what the build declares
   (`Build.conditions`) and are listed in `not_modelled`.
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

## Not done

* A charge-consuming skill (Flicker Strike, `ChargeMethod`) with uptime: consumption and regeneration is a different model.
* Charge supports and uniques are not read from their effects (supports' stat sets, unique item text): declare them in `sources`.
  "Master at Arms" is the Duelist ascendancy start node without stats in the client tables, "Greentusk" a soul core name: no generator to read.
* `gain_maximum_<type>_charges_on_..._%_chance`, "lose all charges" stats and stat ids with "charge" that the lists above do not name are not modelled.
* Reservation of a Herald, life regeneration and leech for Full Life, evasion for "when Hit" events.
* The charge duration base, if the client holds it somewhere not searched.
