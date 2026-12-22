# Glory, Combo, Infusions, Remnants and Darkness (#375)

Opt-in: `ClientScorer.score_resources(build, enemy, scenario)`, with the `catalog.resources/1` snapshot (`from_client` hash `resources`).
`score()`, its rule id and every digest are unchanged. Code: `catalog/resources.py` (what the client states), `combat/resources.py` (the
rules, pure), `evaluation/resource_score.py` (the dps). Steam build 27491293. RVAs are of `PathOfExileSteam.exe` of that build.

One score models one resource (`Scenario.resource`). The build's skill is the main skill; the spender, where there is one, is named in the
scenario with its level and supports. Every support is checked against the skill's types. What a support does beyond the resource and the
damage it is read for is listed in `unread`.

The formulas also read stats that no passive, mod, skill or support of this build has, so the model leaves them out:
`maximum_verisium_infusion_stacks` (0x278cac0, added to the highest type), `<type>_infusion_duration_+%` (0x278ceb0),
`additional_base_combo_stacks_decay_delay_ms` (0x27c0570).

## What the client states

| Value | Source |
|---|---|
| Combo is lost after 6 s without a gain | `GameConstants.BaseComboStacksDecayDelayMs` 6000, popup `Combo` |
| Combo comes from Strikes, on a skill with the same weapon set | popup `Combo` |
| Infusions: 3 of each type, 20 s | `BaseMaximumInfusionCount`, `BaseInfusionDurationMs`, popup `ElementalInfusion` |
| Verisium Infusions replace any type, used last; maximum the highest of the three | popup `VerisiumInfusion`; 0x278cb3e |
| Darkness: maximum 30, 2% more damage per Darkness expended, no decay for 30 s after a gain, then 300 a minute | `BaseMaximumDarkness`, `BaseMoreDamagePerDarkness`, `BaseDarknessDecayDelayMs`, `BaseDarknessLossPerMinute`, popup `Darkness` |
| Glory: the monster's Power per event, one event per 0.5 s per monster and skill, 2 lost per second after 15 s without a gain, none gained while the skill is active unless it is a Banner | popup `Glory` (no `GameConstants` row) |
| Monster Power: Normal 1, Magic 2, Rare 5, Unique 20 | popup `Power` |

The popups are pinned by the SHA-256 of their text: the capture refuses a client whose text changed, or whose `GameConstants` no longer
agree with the numbers read from it.

## The hits of a use

A stat set with `base_deal_no_damage` is never scored: not of the main skill, a spender or an infused use. The flag is read from the
client's stat sets (`no_damage` of the snapshot); a later set has it when the first one has and it does not ignore it. No gem level, quality or
support holds it in this build, and the capture refuses a client where one does. A skill whose first set has the flag needs the caller to name
the set (`Use.part`), except where the client's text says which sets a use triggers (`USE_SETS`):

| Skill | Sets | Hits per use |
|---|---|---|
| Tempest Bell | 2, the impact | 1 |
| | 3, the shockwave when a skill hits the Bell | the declared `events["bell_hit"]` per second while the Bell stands, at most one per 300 ms and 10 per Bell (0x1db5920) |
| Sandblast | 2, the disk | one per 150 ms for its duration, first after one interval (0x2026330): 66 in 10 s |

Model choices: the enemy stays inside the disk; a new Bell replaces the last. Not read: more hits on the Bell from additional uses before
expiry, the shockwave's extra elemental damage and area. A skill that throws several projectiles (the 15 swords of Rain of Steel) counts one
hit per use: the client does not state how many reach one enemy, so its score is a lower bound.

## Glory

* Needed: `active_skill_requires_X_glory` x (100 + `difficulty_of_meeting_conditional_requirement_+%`)% x (100 +
  `support_glory_required_+%_final`)%, truncated (near 0x27c0b70). Maximum: the same, doubled by `skills_maximum_glory_is_double_required_glory`
  (near 0x27c0ce0).
* One event gives X x 100 hundredths of Glory x (100 + generation)%, rounded half away from zero to a hundredth. Generation is
  `glory_generation_+%`, plus the banner one for a Banner, plus `glory_generation_+%_if_you_have_at_least_100_tribute` at 100 declared
  tribute (`Build.spirit_inputs`) or more (0x2823a60). The `hundred_times` stats are hundredths already. Checked at
  0x2823c2f (Heavy Stun), 0x2824a8f (attack hit), 0x28242bf (boosted skill), 0x2824efc (kill), 0x282524f (banners), 0x282547f (every 2 s).
* The body armour generation applies when a body armour is worn (stat text; read in 0x2ac1af0).
* Events. Attack, chaos and elemental hits: the main skill's hits that land, thinned by the 0.5 s rule: the first use that is late enough,
  then a wait for a hit. Ignite and Shock: the chance per hit of the ailment models. Freeze and Heavy Stun: the cycle of the freeze and stun
  models. Enemy hits: the enemy profile. Kills, Warcries, boosted skills, Shades, Life, Ward, Rage and Darkness: declared.
* `glory_uses`: how often the Glory allows a use, from a Markov chain over the Glory held at a use. A use keeps all of its Glory with the
  keep chance, else 40% with the retain chance, else none. The sources of the main skill stand still during the use. Then: gains up to the
  maximum, idle loss, the running instance (its duration by the general rule below), the cooldown, the refund when a banner ends.
* dps: f uses per second of t seconds give (1 - f t) x main dps + f x the spender's damage. A spender that is a buff skill gives
  (1 - f t) x (main dps + uptime x (main dps with the buff - main dps)), uptime = min(1, f x duration). It is used again once the last one
  has ended. When the hit model reads nothing the skill does, the report says so (`effect_not_scored`).
* f is the best rate up to what the Glory allows (`best_rate`): a use that costs more dps than it gives is not made, so more Glory never
  lowers the score. `always_spend` asks for every use.
* A banner has no dps here. `evaluation.resource_score.glory_rate(scorer, build, enemy, scenario, active_s=None)` gives its cost, its Glory
  per second and its placements per second for the model that scores the banner (`score_banner`).
* `%_attack_damage_per_glory_consumed_...`: X% per Glory of the use, at most 60% (the text; the stat id says 100), for 6 s, on the main
  skill. `damage_penetrates_x%_..._per_glory_skill_used_in_last_6_seconds`: X times the uses in 6 s (0x2748adc); between two whole
  counts both are scored and mixed. It needs the passive in the build: the hit reads its row, times the count.

Model choices: gains come at random moments at the mean rate of their source (the client states no order between sources); gains at even
intervals would give a few percent more uses, up to twice as many where a gain comes about as rarely as the idle loss sets in. Keep is
rolled before retain. A skill with a duration is active for it; the main
skill's own Glory buffs are not put on the spender's hit; `glory_generated_from_unique_monsters_+%_final` multiplies the event's Glory
(text; the stat index has no reference to it).

## Combo

* Delay before the loss (0x27c0570): the general skill effect duration (`combat.curses.skill_duration`) of the skill that holds the Combo:
  (6000 ms + flat additional duration) x (100 + duration % - `combo_falloff_speed_+%`)% x (100 + final duration %)%, rounded half away from
  zero; with `fixed_skill_effect_duration` the flat part alone. The spender's supports count.
* Needed: `active_skill_required_number_of_combo_stacks` + `support_combo_finisher_required_number_of_combo_stacks`, x difficulty,
  truncated (0x27c0910, 0x23db07c). Maximum: the needed count, or `skill_maximum_number_of_combo_stacks` (0x23dc470).
* A gain: 1, plus `additional_combo_gain_on_hit`, plus 1 with chance `additional_combo_gain_chance_%` (0x23db3c0). Strikes only, or every
  attack with `can_gain_combo_from_any_attack_hit` (0x23dc262). A skill that needs Combo builds none (0x23dbfdc to 0x23dc009).
* Spent: `damage_+%_per_combo_consumed` x Combo (0x26b2540), `combo_finisher_damage_+%_up_to_40%` x Combo up to 40% (0x26c3f30),
  `support_combo_finisher_damage_+%_final` (0x26b4eb8), `support_culmination_damage_+%_final_per_combo_stack` x Combo (0x26b87ba).
* `combo_uses`: the mean uses of the main skill until the Combo is held, exact for a hit chance per use, with the loss when no use lands
  within the delay. dps: the damage of those uses and of the spender over their time, or over the spender's cooldown if that is longer (the
  main skill fills the rest). A rotation with less dps than the main skill alone is not made, unless `always_spend`.

Model choices: a use that hits several enemies counts one gain (the executable keeps a list of the actions counted; read, not proven); a
spender with a maximum and no needed count is used at the count with the best dps, unless `stacks` is declared.

## Infusions

* Maximum per type: 3 + `maximum_<type>_infusion_stacks` + `additional_maximum_infusion_stacks` (0x278cdbf). Duration: 20 s x (100 +
  `infusion_duration_+%`)% (0x278ceb0). Kept with chance `chance_to_not_consume_infusion_%`, and the Archon variant for the declared share
  of time (0x282c93c); the use still counts as consuming.
* Consumed: one per use by a skill with `active_skill_consumes_a_<type>_infusion`, unless a support says it cannot (0x278cfb6, 0x278d797).
  Spark holds the infused stat set and the skill type, not the stat; its description names the Cold Infusion.
* Sources are named in the scenario: a skill of type `GeneratesInfusion`, used as often as its client cooldown (or, with none, its
  duration) allows, or at a declared rate. Siphon Elements: its chance per Ignite, Freeze or Shock of the main skill.
* A Remnant's Infusions: x (100 + additional Remnant chance, with the source's own supports)% x 2 when Remnants reappear once x (100 + duplicate chance)% x the declared
  share collected. Then the chances of one more of the same type and of one of another type (either other type equally: model choice).
* `infusion_chain`: the stationary distribution of the counts at the start of a use, for all the types the skill consumes together. A use
  takes one of each type; the types it has none of take one Verisium Infusion each, in random order while they last (0x1ce0070). Model
  choice: each Infusion is kept on its own roll. No code that rolls it was found (the calculated chance 0x282c910 is read once, in 0x1d90980,
  where the stacks held count as stacks / (1 - chance): what one roll per Infusion gives on average). Then the held ones age over the use time and the sources add theirs. Ageing is random per Infusion, as for the charges of
  `combat.uptime`: against a simulation the share is exact without expiry and at most 0.05 low with 20 s.
* The infused use: `arc_damage_+%_final_from_infusion_consumption` and `firestorm_damage_+%_final_if_consumed_fire_infusion` as more damage
  (Lightning Tendrils holds the Arc stat).
* Comet, Spark, Ball Lightning, Frost Wall, Frost Darts and Ember Fusillade have an infused stat set, a second set that ignores the damage
  of the first one. The hit model refuses such a set, so the score of these skills is refused with that reason, not given without the
  infused damage. `infused` of the snapshot names the set and whether it replaces the hit or is added to it (from the descriptions).
* "consumed an Elemental Infusion Recently": the uses that consume, in 4 s. "collected in the past 8 seconds": the pickups. "if you have an
  Infusion": the pickups in the duration, for a support that stops the skill from consuming. These uptimes replace declared conditions; a
  build that declares one as well is refused.

## Darkness

* Maximum: 30 + `maximum_darkness` (part of 0x27bd94d). More damage of an Ambushing attack: 2% x the Darkness expended x (100 +
  `skills_count_as_consuming_darkness_amount_+%`)% x the supports' final percents (0x27bd500 to 0x27bd7b0), on the attack's hits (0x26becb2).
* Regeneration per minute: `base_darkness_regeneration_per_minute`, and Grim Bargain's share while a crit was dealt Recently (0x27bdad0).
* Chaos damage per Darkness spent in 8 s: min(30%, X x the Darkness spent) (0x26d5088). Ambushes more than 8 s apart find none spent: only
  the uses in the 8 s after one have it.
* Between two Ambushing attacks the income fills the pool; the attack expends min(maximum, income x interval). dps: the share of uses that
  Ambush (declared) scored with the Ambushing wordings and the more damage, the rest without.

Model choice: `darkness_gained_+%` raises the regeneration too, as in `combat.darkness`. Eclipse is `score_eclipse` (docs/specs/darkness.md);
it does not put this damage on the Ambushes it counts.
