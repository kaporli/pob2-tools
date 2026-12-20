# Energy trigger skills: meta gems scored at their trigger rate (#329, opt-in)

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

Declared by the caller (`TriggerScenario`): the enemy rarity, its level, an optional base power (the client's average monster, 1,
otherwise), cooldown recovery, and for the Energy source the build itself (`Build` of the skill that causes the events).

## Which meta gems

Modelled: Cast on Critical (a Critical Hit of the source skill), Fire Spell on Hit and Thundergod's Wrath (a Hit of a Melee Attack
source). Refused with a reason, not scored: every other Energy rule.

* Ailment based (Shock, Freeze, Ignite, Elemental Ailment, Ranged Attack on ...) need an ailment model that is not there.
* Cast on Block, Dodge, Charm use, Stunned, Damage Taken, Melee Kill, Melee Stun, Death, Minion Death, Channelling, Invocations: the engine has
  no event model for them (none is scored).
* Unit of the Energy stats ("centienergy"). The handlers in `skill_stat_descriptions.csd` divide most families by 100
  (`divide_by_one_hundred_2dp_if_required`: Cast on Critical, the Hit gems, Block, Ignite, Shock, Freeze), so a stat of 100 gives 1 Energy.
  A few handlers do not divide and show the raw value: Cast on Death (`cast_on_death_gain_X_centienergy_on_death` 100 beside a maximum of
  100, so a raw unit), Cast when Damage Taken (30) and Cast when Stunned (50), which are raw by plausibility next to spell costs of tens of
  Energy. Cast on Melee Kill (300), Melee Stun (200, 1000) have a raw text but a per-Power name and are unsettled: refused. The model
  reads the divisor from the format string of each stat and refuses a stat whose handler does not divide by 100.
* A stat is only modelled when its text states the divisor 100 (`plan` refuses otherwise).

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
4. The Energy beyond the maximum is lost (client text), so a trigger takes a whole number of events.
5. Only base cast time sets the Energy cost: the Energy text says total use time modifiers count double; plain spells have none, and the model
   does not read such modifiers.
6. All socketed spells fire on every trigger. A spell on cooldown is skipped for that trigger and its Energy is still spent. A spell with
   more than one stored use is refused.
7. Triggered skills cannot feed the meta gem (client text): only the declared source skill produces events. Several sources are not summed.
8. Energy modifiers other than the meta gem level and the two supports (ascendancy and tree sources, "if crit recently") are not read.
9. Enemy rarity and level are declared; Unique power is the client's fixed 20.

## Oracle

The oracle uses the best Energy source among all its skills, which includes the default attack of an equipped weapon (Mace Strike); the
rows record the picked source and the engine scores that source. Parity is within 1 percent on every row.

PoB 0.26.0 (2e216b1) as test oracle only (`scripts/trigger_oracle.py`, `scripts/check_trigger_skills.py`): see
`docs/evidence/TRIGGERS/README.md`.
