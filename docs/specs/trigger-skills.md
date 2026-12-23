# Energy trigger skills: meta gems and Invocations scored at their trigger rate (#329, opt-in)

A meta gem gains Energy from an event and, on reaching its maximum, triggers every spell socketed in it and loses all its Energy.
`evaluation.trigger_score.score_trigger` scores the spells at that trigger rate and leaves `ClientScorer.score` untouched: every default
result and pinned digest is the same. Code: `catalog/trigger_skills.py` (snapshot `catalog.trigger_skills/1`), `combat/triggers.py` (the
rules), `evaluation/trigger_score.py`. Tests: `tests/unit/test_trigger_skills.py`. Evidence: `docs/evidence/TRIGGERS/README.md`.

## What is client data

| Item | Source |
|---|---|
| Energy per event: the constant `X` of the meta gem's stat, and its unit (divide by 100) | stat set constants (`cast_on_crit_gain_X_centienergy_per_monster_power_on_crit`: 100) and the divisor in the format string of `skill_stat_descriptions.csd` (`divide_by_one_hundred_2dp_if_required`), kept per stat in the snapshot (`stat_text`) |
| The rule that Energy is per Monster Power, modified by the share of the enemy's Ailment Threshold the hit deals | client text of the same stat ("Gains {0} Energy per Power of enemies you Critically Hit with Skills, modified by the percentage of the enemy's Ailment Threshold the Critical Hit will deal") |
| Trigger at maximum Energy, maximum Energy is the total of the socketed skills | implicit stats `generic_ongoing_trigger_triggers_at_maximum_energy`, `generic_ongoing_trigger_maximum_energy_is_total_of_socketed_skills`; text "Trigger all Socketed Spells and loses all Energy on reaching maximum Energy" |
| Energy cost of a spell: 1 per 10 ms of base cast time | `generic_ongoing_trigger_1_maximum_energy_per_Xms_total_cast_time` (10) on the hidden support; `GrantedEffects.CastTime` of the spell |
| Which hidden support a meta gem applies | `GemEffects.AdditionalGrantedEffects` |
| Energy modifier of the meta gem by gem level | per-level stat `energy_generated_+%` of its stat set |
| Boundless Energy, Energy Retention | `energy_generated_+%`, `trigger_skills_refund_half_energy_spent_chance_%` (35: each spell refunds half its cost) |
| Damage of triggered skills: 20 percent less | `trigger_meta_gem_damage_+%_final` (-20) on the hidden support |
| Energy from a source skill that is not a plain hit (Incinerate and so on) | `active_skill_energy_generated_+%_final` of the source effect |
| Spell cooldown | `GrantedEffectsPerLevel.Cooldown`, held to the server tick as `combat.timing` does |
| Monster Power: Normal 1, Magic 2, Rare 5, Unique 20, average monster 1 | the `KeywordPopups` text of Power, parsed (`monster_power`) |
| Ailment Threshold by monster level | `DefaultMonsterStats.AilmentThreshold` |
| Channelled skills cannot be triggered; Energy cannot be gained from triggered skills | `KeywordPopups` Trigger and Energy |
| Shock and Freeze Energy: per Power of the enemy, no Ailment Threshold term; Ignite Energy: per Power, modified by the share of the Ailment Threshold the Ignite deals | the text of each stat (`cast_on_shock_...`, `cast_on_freeze_...`, `cast_on_ignite_...`, the `elemental_invocation_...` ones, divisor 100); `plan` checks the text states the rule it applies |
| Invocations: Energy is stored up to the gem's maximum and spent to trigger the socketed skills, several times if the Energy pays for it | `KeywordPopups` Invocation; `generic_ongoing_trigger_maximum_energy` (500), the hidden support's `generic_ongoing_triggerer_is_invocation_skill`; the Invocation's cooldown (200 ms, 1 use) from `GrantedEffectsPerLevel` |
| Maximum Energy of an Invocation: base x max(0, (100 + increased) / 100), rounded half away from zero; increased = `invocation_skill_maximum_energy_+%` (Invocations only) + `skill_maximum_energy_+%` | executable, function RVA 0x2816800 (reads `skill_is_invocation_skill`, both increases and `generic_ongoing_trigger_maximum_energy`; 100.0f at data 0x3bd663c, 0.5f and -0.5f at 0x3bd59e0 and 0x3bd77f8) |
| Energy cost of a socketed skill: (base cast time + 2 x added total cast time) ms, integer-divided by the ms per Energy | executable, function RVA 0x27c4be0 (reads the cost stat, `virtual_base_spell_cast_time_ms`, `total_cast_time_+_ms`; `idiv`) |
| The build's Energy modifiers: increased (`energy_generated_+%`), more (`ascendancy_energy_generated_+%_final`), doubled (`energy_generation_is_doubled`), refund chance, Invocations' maximum Energy and half cost chance | `stat_descriptions.csd` text of each stat ("Meta Skills gain X% increased Energy", "X% more Energy", "Energy Generation is doubled", "Invocated Spells have X% chance to consume half as much Energy") |

Declared by the caller (`TriggerScenario`): the enemy rarity, its level, an optional base power (the client's average monster, 1,
otherwise), cooldown recovery, and for the Energy source the build itself (`Build` of the skill that causes the events). Shock and Freeze events
come from the elemental ailment model (`ClientScorer.score_elemental`, `TriggerScenario.elemental`), Ignites from the ailment model
(`ClientScorer.score_ailments`, `TriggerScenario.ailments`), kills from `TriggerScenario.events` (a declared kill rate or `derive_kills`).

## Which meta gems (and what stays refused)

Modelled: Cast on Critical (a Critical Hit of the source skill), Fire Spell on Hit and Thundergod's Wrath (a Hit of a Melee Attack
source), Cast on Shock, Cast on Freeze, Cast on Ignite and Cast on Elemental Ailment (the source's Shocks, Freezes and Ignites), Elemental
Invocation (the same events, as an Invocation) and Reaper's Invocation (Melee kills; the kill rate is declared or derived from the dps, so its
stats count as `modeled_declared`). Added with the triggered skills (#329):

| Gem | Energy | Event rate |
|---|---|---|
| Spellslinger | value / 100 per 10 ms of base cast time of a Spell cast (the text says value / 10 per 0.1 seconds: the same) | the source's uses |
| Cast while Channelling | value per second (whole Energy, in id and text) | a Channelled source, all the time |
| Cast on Block | value / 100 per Block | declared `block` per second |
| Cast on Dodge | value / 100 per metre rolled | declared `dodge_roll_metres` per second |
| Cast on Charm Use | value / 100 per charge used | declared `charm_charges` per second |
| Cast on Minion Death | 50 (100 / value) per death, times the Power of the Minion | declared `minion_deaths` per second: Persistent Minions killed, each counted times its Power |
| Barrier Invocation | 1 per N Energy Shield lost to a Hit | declared `energy_shield_lost` per second |

These do not read Monster Power or the Ailment Threshold. A gain in small steps (metres, seconds, Energy Shield) loses no Energy at a
trigger; a Block, a charge or a death does (choice 4 below). That the Power multiplies the 50 is inferred: the text says "modified by". The
penalty for a Minion far under your level is not read: declare fewer deaths. Refused with a reason, not scored: every other Energy rule.

* Curse on Block: the same Energy as Cast on Block, but its hidden support takes only skills that apply a Curse, which are no Spells that hit.
* Ranged Attack on Shock, Freeze and Ignite, Arcane Archery: they trigger attacks (cost per attack time); the model scores triggered spells only.
* Cast on Death, Dark Invocation (Darkness gained), Feral Invocation (a clone that uses attacks), Manaforged Invocation (no description text for its Energy stat): the engine has no
  event model for them, or the triggered skill is not a spell the hit model scores.
* Unit of the Energy stats ("centienergy"). The handlers in `skill_stat_descriptions.csd` divide most families by 100
  (`divide_by_one_hundred_2dp_if_required`: Cast on Critical, the Hit gems, Block, Ignite, Shock, Freeze, the Elemental and Reaper's
  Invocations), so a stat of 100 gives 1 Energy. A few handlers do not divide and show the raw value: Cast on Death
  (`cast_on_death_gain_X_centienergy_on_death` 100 beside a maximum of 100), Cast when Damage Taken (30), Cast when Stunned (50), Cast on
  Melee Kill (300), Cast on Melee Stun (200, 1000). The name and the shown unit disagree, so these stay refused. Searched for the rule that settles the unit: the full dump
  (`index.sqlite`: each stat id, "centienergy", "Cast when Damage Taken") holds the format strings above, `OngoingTriggerVariations` (each gem's
  Energy stats and the buffs that hold its Energy count, no unit) and `CharacterPanelStats` (the character panel rows), and no unit or scale. The executable (`PathOfExileSteam.exe`, build 27491293; `scripts/exe_stat_loads.py`, result
  counts in `docs/evidence/TRIGGERS/exe-stat-loads.json`) shows no code-immediate load (`mov edx, <Stats row + 1>`, the getter's call form) of any
  Energy gain stat: `cast_on_crit_...` 17534, `cast_on_shock_...` 17527, `cast_on_freeze_...` 17528, `cast_on_ignite_...` 17529,
  `cast_on_melee_kill_...` 17530, `cast_on_death_...` 17531, `cast_when_stunned_...` 17532, `cast_on_damage_taken_...` 17533,
  `cast_on_melee_stun_...` 17657 and 17658, `elemental_invocation_..._on_shock` 19468, `melee_kill_invocation_...` 19683,
  `spellslinger_invocation_...` 22571 (the few byte matches are not that instruction). It does show loads of the cost (RVA 0x27c4c0f), the
  maximum (0x281690b), `skill_maximum_energy_+%` (0x28168c5), `invocation_skill_maximum_energy_+%` (0x2816879) and `energy_generated_+%`
  (0x27c501b). No load in that form is what the scan shows, not proof the client never reads the stats; the Energy gain looks applied
  server-side. The refusal rests on the disagreement between the stat name and the unit its description shows. Crit, Shock, Freeze and
  Ignite have no such load either; they are modelled because their description divides by 100 as their name says.
* A stat is only modelled when its text states its divisor and its rule (`plan` refuses otherwise).

Other triggers (the item and support granted `Triggered` skills such as Dreamer's Wrath, the Herald of Chayula additional effect) do not
use Energy and each has its own condition; they are not in this change. Dreamer's Wrath is a `Triggerable` Attack with no hit damage of
its own (`display_statset_no_hit_damage`, `base_deal_no_damage`): the explosion damage lives in the Herald of Chayula stat set and
converts Decay consumed, which needs the additional-effect rows of #323 and the Decay layer. Open target case.

## Model (choices for #135)

Per event: energy = min(X/100 x Power x damage / Ailment Threshold, Power) x (1 + Energy modifier) x (1 + source modifier), cut down to
a whole centienergy (unverified: no client source states this rounding; the oracle rounds Energy gains down to 0.01 and the model matches it). Events per trigger = ceil(maximum / energy), with the refund: each spell independently pays half its cost with the
Retention chance. Trigger rate = events per second / events per trigger, each spell held to 1 / its cooldown. Triggered damage per cast
is the hit model's expected damage of the spell at its own gem level (hit chance and crit). The hidden support's rows join the spell's own pools: its increased damage (`damage_+%` by meta gem level) is added to
the spell's other increased damage (100 + 400 percent is x6, not x10) and `trigger_meta_gem_damage_+%_final` is a more multiplier
(`HitRequest.extra_increased`, `extra_more`; default empty). The spell's mana is not paid. `total_dps` = the source's community dps + the triggered dps. Choices:

1. The base Energy of one event is capped at Power: the text says "the percentage of the Ailment Threshold the hit will deal", and a percentage
   of a threshold is at most 100.
2. The damage is the unmitigated landed hit: a Critical Hit (crit multiplier applied) for crit events, the hit averaged over crits for hits.
3. Events per second are the source's use rate x strikes x hit chance (x crit chance), from the timed replay (`combat.uptime.trigger_rates`).
4. The Energy beyond the maximum is lost, so a trigger takes a whole number of events. By the text of the trigger stat (`skill_stat_descriptions.csd`) the gem
   loses all its Energy when it triggers. A steady gain (metres, seconds, Energy Shield) has no overflow because its steps are taken
   as infinitely small: a model choice, the client states no step size (dump: "maximum Energy", "excess Energy"; the executable has no reader).
5. Only base cast time sets the Energy cost: the Energy text says total use time modifiers count double; plain spells have none, and the model
   does not read such modifiers.
6. All socketed spells fire on every trigger. A spell on cooldown is skipped for that trigger and its Energy is still spent. A spell with
   more than one stored use is refused.
7. Triggered skills cannot feed the meta gem (client text): only the declared source skill produces events. Several sources are not summed.
8. The build's Energy modifiers are read from the source build's nodes, items and jewels (`ClientScorer.raw_stats`): increased Energy joins the
   gem level and the supports in one pool, more and doubled multiply. Conditional ones ("if crit recently", "on full mana", "per spell crit
   recently") are not read.
9. Enemy rarity and level are declared; Unique power is the client's fixed 20.
10. Shocks per second = landed hits per second x the elemental model's chance to Shock per hit; Freezes per second = the elemental
    model's steady state of the freeze bar (`combat.poise_bar`); Ignites per second = landed hits per second x the ailment model's chance to Ignite per hit. An Ignite's
    damage for its Energy is the ailment model's damage of one Ignite before the enemy's mitigation (as choice 2 for hits).
11. A gem with several events (Cast on Elemental Ailment) uses the mean Energy per event weighted by each event's rate, then choice 4.
12. An Invocation keeps its Energy, so a trigger takes the mean Energy it pays over the Energy per event (no whole number of events). It is
    assumed to be used whenever it can pay a trigger, so it never sits at its maximum. Each use triggers as many times as its stored Energy pays
    (whole, at the mean cost), and one use per cooldown (held to the server tick) caps the rate. The refund and half cost chances combine per
    spell: half cost or a refund saves half, both save three quarters.
13. The triggered spells are scored with the wordings "for Triggered Spells" (and for an Invocation "for Invocated Spells", "for Invocation
    Spells") holding: the hidden support gives them the Triggered type, so the hit model applies the rows that need those wordings.
14. Energy Capacitor (`skill_maximum_energy_+%`) on a gem whose maximum is the total of its socketed skills is refused: the executable applies
    the increase to `generic_ongoing_trigger_maximum_energy`, and how the client sets that stat for such a gem is not in the client files.
    In the coverage map the stat is `partial` (Invocations only).
15. Freeze-fed Energy (Cast on Freeze, the Freeze stats of Cast on Elemental Ailment and Elemental Invocation) uses the Freeze rate of the
    elemental ailment model, which applies the client's `FreezeThresholdModifier` (500 percent) for `FreezeModifierDuration` (14 s) per
    Freeze, stacking (docs/specs/elemental-ailments.md). On `coea-fireball-frostbolt-rare-l20` it was 12 times the oracle's rate and is
    now within 1 percent (one Freeze each 70.0 s against 69.6 s; the oracle keeps a fixed hit clock) once the engine is given the oracle's enemy, a
    Unique boss with 938 percent Poise Threshold. Same algorithm and inputs, so not independent evidence. The stats
    are counted modeled. How the server turns a hit into its share of the threshold stays a model choice of the elemental model.

## Oracle

The oracle uses the best Energy source among all its skills, which includes the default attack of an equipped weapon (Mace Strike); the
rows record the picked source and the engine scores that source. Parity is within 1 percent on every row.

PoB 0.26.0 (2e216b1) as test oracle only (`scripts/trigger_oracle.py`, `scripts/check_trigger_skills.py`): see
`docs/evidence/TRIGGERS/README.md`.
