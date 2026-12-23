# Shock, chill, freeze and electrocute (#344, opt-in)

Parent #80, #23; extends the ailment layer of `docs/specs/ailments.md` (#315, #328). With the opt-in
`ClientScorer.score_elemental(build, enemy, scenario)` (`scenario` is a `combat.elemental.Scenario`) the hit score gains the effects of the four
elemental ailments: the damage taken multiplier (shock and the damage electrocuted enemies take), the enemy's action speed (chill), its downtime
(freeze and electrocute) and the enemy's hit rate in the survival numbers; and what the enemy's hits do to the player (shock, chill, freeze). `score()`, `score_ailments()` and every pinned digest are unchanged. The
snapshot `catalog.elemental_ailments/2` exists only when given to `from_client(..., hashes={..., "elemental": H})`; rule id `client-score/1+elemental`.
Evidence: `docs/evidence/elemental-ailments/`. What remains is at the end.

## What is client data

| Item | Source |
|---|---|
| Shock chance: 1 percent per 4 percent of the target's Ailment Threshold dealt as lightning damage | Shock popup; GameConstants `ShockChanceMultiplier` 25 (parsed, a mismatch refuses the snapshot) |
| Shock magnitude 20 percent increased damage taken; 8 seconds (4 on players) | Shock popup; `BaseShockMagnitude` 20, `BaseShockDuration` 8, `BaseShockDurationPlayer` 4 |
| Chill: cold hits chill without a chance; magnitude from the damage over the Ailment Threshold, minimum 30 percent (smaller chills are ignored), default maximum 50; 8 seconds (2 on players) | Chill popup; `ChillEffectMultiplier` 100, `ChillMaxEffect` 50, `BaseChillDuration` 8 |
| Chill effect on the enemy: `action_speed_+%_final_from_chill`; Shock: `base_damage_taken_+%_from_shock` | BuffDefinitions rows `chilled`, `shocked` (merge mode 13) |
| Freeze: cold damage builds Freeze up, 100 percent freezes (the target cannot move or act); 4 seconds (2 on players); consumed 1 more time from Rare and 2 from Unique enemies | Freeze, Frozen popups; `FreezeDuration` 4000/1000, `FreezeDurationPlayer`; rows `frozen` |
| Electrocute: only lightning from skills or effects that allow it builds Electrocution; same consume counts. Duration: choice 6 | Electrocute popup |
| Buildup per hit uses `FreezeDamageScale` 2.1 and `ElectrocuteDamageScale` 1.7 over the monster's Poise Threshold | GameConstants; DefaultMonsterStats `PoiseThreshold` (level 82: 236905); the executable multiplies the hit's share of the threshold by the scale (below) |
| Every Freeze makes the next buildup 500 percent harder for 14 seconds, every Electrocute for 15 seconds | `FreezeThresholdModifier` 500, `FreezeModifierDuration` 14, `ElectrocuteThresholdModifier` 500, `ElectrocuteModifierDuration` 15; use read from the executable (below) |
| Poise Threshold by rarity: Magic 26, Rare 125, Unique 500 percent more; per additional player 50 percent, and 10, 30, 85 more on Magic, Rare, Unique | the monster rarity modifiers in `Mods` (`poise_threshold_+%_final_from_rarity`, `poise_threshold_+%_final_per_additional_player`); Monster.ot |
| Buildup decay: monster 5 percent a second after 8 seconds without buildup, character 50 percent after 2 seconds | Monster.ot, Character.ot `poise_decay_delay_ms`, `poise_decay_%_per_second` |
| Player's Ailment Threshold: half of maximum Life | `PlayerAilmentThresholdLifeFactor` 0.5; use read from the executable |
| Primed at 40 percent buildup (Magic 50, Rare 60, Unique 70) | PrimedFreeze, PrimedElectrocution popups; the same numbers in the executable, 0x221a2f0 |
| A Freeze is consumed 1, 1, 2, 3 times before it goes (Normal, Magic, Rare, Unique), a Shock once | Freeze popup, `BuffCustomConsumptions` |
| Maximum Chill magnitude of a build: the larger of the two override stats | 0x27cb9c0 |
| Drenched: 50 percent more chance to Shock, 25 percent more Freeze buildup | Drenched popup; `DrenchedShockChanceMultiplier`, `DrenchedFreezeBuildupMultiplier` |
| Modifiers to Ailment Application apply to Shock chance and to Freeze and Electrocution buildup | AilmentApplication popup |
| Electrified Impale explosion: 40 percent of the stored damage, lightning, can electrocute; 800 percent more Electrocution buildup | ElectrifiedImpale popup; `ElectrifiedImpaleAOEMoreElectrocutionBuildup` 800 |
| Slow: 15, 30, 50 percent less effect on Magic, Rare, Unique monsters; 10 percent less per player beyond the first; never below 25 percent of base speed | Slow popup |
| A consumed debuff leaves the enemy immune to it for 1 second | Consume popup |
| Jolt: 5 percent more lightning damage taken for the Electrocute duration | Jolt popup |
| Strongest instance of a debuff applies unless stated | Debuff popup (parsed; the qualifier is required) |
| Ailment Threshold per monster level | DefaultMonsterStats `AilmentThreshold` (level 82: 71303) |
| Stat vocabulary, each must exist in `Stats`, English text kept | `catalog/elemental_ailments.py`: `VOCAB` (what the build inflicts), `SELF_VOCAB` (what the player suffers), `SCOPE`, `LOCAL`, `CONDITION` (when a stat applies) |
| The skills' own ailment stats, per level and part | the skill stat sets (`skills` of the snapshot) |

## Engine rules (`combat/elemental.py`)

* **Increased and more**: chance, magnitude, duration and buildup are each `base x (1 + sum of increased) x (1 + more) x ...` with every more multiplier on its
  own. +50 percent increased and 30 percent more is x 1.95.
* **Shock** per hit: `(lightning damage x ShockChanceMultiplier / threshold + base chance) x (1 + increases) x (more: Drenched, the skill's final)`,
  capped at 100 (`always_shock` is 100). The more multipliers also apply inside the base chance, as in the client (0x277e940, then 0x2812510). The damage is the one after the enemy's mitigation. Magnitude `20 x (1 + increases) x finals`, at least
  `shock_minimum_damage_taken_increase_%`, at most 50 plus the maximum's stats (choice 13). Hit and crit are two classes of magnitude. Time on the enemy: `1 - (1 - p) ^ n` for the n hits of one duration, averaged over the two
  whole numbers around it.
* **Chill** per hit: `ChillEffectMultiplier x cold damage / threshold x (1 + increases) x finals` on the mitigated damage, ignored below 30, at most 50 (the
  minimum of `chill_minimum_slow_%` lifts a smaller chill instead of ignoring it). An override stat replaces the 50. The strongest chill of the hits in one duration applies. Enemy action
  speed `1 - time-averaged magnitude`.
* **Freeze** per hit: `FreezeDamageScale x cold damage / Poise Threshold x 100` percent of the bar, times `1 + (freeze buildup + elemental ailment chance
  increases)`, times the finals and Drenched. Poise Threshold = the level's row x the monster's own percent x rarity x players x `threshold_inc`.
* **Electrocute**: the same with 1.7 and only the damage that `all_damage_can_electrocute`, `local_all_damage_can_electrocute` or
  `base_lightning_damage_can_electrocute` allows; `Scenario.impale_explosions` adds explosions per second (40 percent of the stored damage, 800 percent
  more buildup), each a whole event beside the hits.
* **The two bars** (`combat/poise_bar.py`): the bar triggers at 100 percent and starts again at 0. Each trigger adds 500 percent to one list that both bars
  read, for 14 or 15 seconds from the trigger. The buildup of a hit is divided by `1 + the sum of the list`. A bar does not build while its own state is
  held. The bars are followed hit by hit over 40000 hits or 4000 triggers: a hit lands, crits, freezes outright or is avoided as a whole. The first fifth is
  left out. Results: events per second, share of time held, share of time either holds.
* **A helpful stat can lower the result with two bars.** Freeze and Electrocute make each other harder, and they overlap when they trigger together. With
  equal bars at one hit a second, 23.5 percent a hit gives 36 percent of the time frozen or electrocuted, 24 percent gives 22: both then fill on the same hits.
  This follows from the client's shared list and whole hits. With misses, crits and different buildups the two fall out of step and the drop is smaller. One bar alone
  has no such drop.
* **A second Shock or Chill** (`can_apply_additional_shock`, `can_apply_additional_chill`): the two strongest of the hits in one duration count. Two Shocks add up,
  two Chills are two factors of the action speed (0x276ec80, 0x2793b70). The Slow popup's lesser effect applies to each. That the second one has its own full magnitude
  is the engine's reading of the text: the value the buffs `additional_shock` and `additional_chill` get is in no readable table, so both stats are `partial`.
* **The share byte** (`combat/hit_share.py`): the share of a hit is stored in 3 bits of exponent and 5 of fraction, so in steps of 1.6 to 3.1 percent of its value, from
  1/2048 to 31/16 (0x2208ce0). An average over the damage range is taken after the rounding. The points of a hit are rounded to a whole number after the list.
* **Primed**: a skill with `has_freeze_cull` or `active_skill_can_overload` applies the state at 40, 50, 60 or 70 percent of the bar.
  `crowd_control_effects_are_triggered_at_%_poise_threshold_instead` replaces the 100 percent. The lower of the two counts.
* **Consume** (`combat/consume.py`): each landing hit of a consuming skill uses the Freeze or Shock up and deals the stat's final damage with that hit; the hit that
  applied it does not consume it. Afterwards the enemy is immune for 1 second. Only one benefit counts at once, the larger. The Freeze or Shock of another skill is
  declared (`Scenario.supplied`: times a second, magnitude). With an own and a declared one the better counts, not both: a lower bound. The magnitude of a declared Shock is
  required and counts up to the maximum. The immunity costs the hits that land in it: with a Shock always at hand a hit each 2.4 seconds consumes every time, one each
  0.25 seconds every fifth time. When the debuffs come too often to be used one by one, hits and debuffs are followed one by one at steady rates, averaged over
  their phase. The hit that consumes the skill's own Shock or Freeze is the one that meets it, so its bonus multiplies the full damage taken, not the average
  (always Shock, 80 percent more, a hit a second: 1.58, not 1.1 x 1.4). `score_supported` has the same bonus, `score_uptime` takes a Shock the hits consume for its share
  of the time, and events on Shock (triggers, held buffs, resources, supports) count the Shocks applied (`applied_per_hit`): one a cycle.
* **Runes and cores**: with the `socketables` snapshot their stats are read as those of the items (`raw_stats` holds none). `score_elemental` and the enemy states of
  `score_uptime` read one list of stats (`ClientScorer._ailment_rows`). Strikes that alternate between two weapons
  (`Build.hands`) are refused.
* **Damage taken**: shock, electrocute (`electrocuted_enemy_damage_taken_+%`), freeze (`frozen_monsters_take_increased_damage`), chill
  (`enemies_chilled_by_hits_take_damage_increased_by_chill_effect`) and Jolt are increases weighted by their share of time and added up.
* **On the player** (`combat/elemental_taken.py`): threshold `(0.5 x Life + flat + a share of Energy Shield) x increases`; Shock and Chill as above with the
  player durations; the Freeze bar is maximum Life, scale 2, 2 seconds. Avoidance, immunity, self durations, effects and Slowing Potency are read. The slow of a Chill is
  a whole percent, scaled by the potency, cut to a whole percent again and at most 75 (0x2793450, 0x2793040; `combat/action_speed.py`). Shock raises
  the damage the player takes in the survival numbers; Chill and Freeze lower the player's `dps`.
* **Effects**: enemy output factor `(1 - downtime) x action speed`. The score's `dps` is the hit `dps x damage taken multiplier x consume multiplier x the player's output factor`.
  In the survival numbers the enemy hit rate is multiplied by the enemy's output factor (`ElementalScore.survival`: time to death and survives, the
  community values beside them).

## Model choices (#135)

Not client values; each is a choice of the engine:

1. **What the server does.** It sends each hit's share of the threshold as one byte per bar. The client multiplies the share by the intermediate Poise Threshold
   and the scale, and the bar's maximum is `poise_threshold`. Unverified: that the server's share is damage over that same intermediate threshold. The engine assumes it, so
   the threshold cancels and a hit gives `damage x scale` points. Which damage the server divides (before or after mitigation) is not in the client: the engine
   takes it after mitigation, as in the Heavy Stun model (#345).
   How the server rounds the byte is not in the client (searched: the decoder's callers and neighbours, the constants of the format). `Scenario.share_rounding` is
   "nearest"; "down" and "up" give the bracket, "exact" leaves the byte and the whole points out. A share above 31/16 is cut to it.
2. Chill magnitude is `ChillEffectMultiplier` percent of the damage over the threshold. The popup states that it depends on the chilling damage over the
   threshold, with the minimum and maximum; the slope is the model's.
3. Hits come at a steady rate; the share of time an ailment is on is `1 - (1 - p) ^ n` over the hits in one duration (powers rounded to 12 digits).
4. Hits have no fixed phase to the end of a state or of a modifier: the hit after a trigger comes half to one and a half intervals later (uniform), all others one
   interval after the last. So one bar gives no jumps from a small change of attack speed or duration. The random numbers are fixed lists of 4096 equally spaced
   values in a fixed order, so a result repeats exactly; the error against a plain random simulation is below 4 percent in the tests, mostly the simulation's own.
5. Increases to ailment application are added to the buildup increases (the popup names them; whether they add or multiply is not stated).
   `hit_damage_electrocute_multiplier_+%` has no reader in the executable (server side); it is used like the freeze one.
6. An Electrocute lasts 4 seconds before modifiers, 2 on a player: the code outranks the text. 0x221b880 is the only code that starts one. It takes `FreezeDuration` or
   `FreezeDurationPlayer`, applies the electrocute duration stats (which nothing else reads) and writes the milliseconds into the hit record; the Electrocute handler
   0x2223d00 starts the state with that time. The popup and `ElectrocuteDuration` say 5 seconds, but that constant has no reader, and the buff
   `electrocute_display_buff` has neither stats nor a time.
7. Enemy rarity, players and the monster's own `MonsterVarieties.PoiseThreshold` percent (`Scenario.rarity`, `players`, `poise_percent`) are declared: the
   enemy profile holds none of them. A boss has several hundred percent, so its Freeze rate is far below a plain Unique's. The Slow popup's rules are applied to chill, the
   only action-speed reduction modelled: 15, 30 and 50 percent less slow effect on Magic, Rare and Unique monsters, 10 percent less for each player beyond the
   first, and never below 25 percent of base speed (all parsed from the popup).
8. Consume (popup): a debuff the build consumes gives the enemy 1 second of immunity to it. Consumption is declared per ailment
   (`Scenario.consumed`: seconds the ailment lasts before it is consumed); buildup during the immunity is not counted. A declaration replaces the hits of a consuming
   skill, which then gain nothing from that ailment. Without a declaration only the hits of a consuming skill consume (`combat/consume.py`).
9. Jolt (popup): each Electrocute applies a Jolt, 5 percent more lightning damage taken for the Electrocute duration; the lightning share of the hit gets it
   for the electrocute time share (`effects["jolt_multiplier"]`). One Jolt per Electrocute is the model's reading of "each Jolt".
10. The skill's own ailment stats are read from its stat set (level and part). Those of supports are not: declare them in `Scenario.stats`.
    A support listed twice in the build, or one of its stats given twice, is refused (the rule of `score_dot`).
11. On the player: the enemy's hits are average, a blocked hit applies nothing, and the enemy may inflict each ailment. An avoided hit builds no Freeze; the others
   build all of theirs.
12. The magnitude modifiers of a Chill come before its limits (30 percent at least, 50 at most) on both sides: the client's own Chill estimate (0x28151d0) multiplies by
   them first. "Effect of Chill on you" is one of them for the engine; no client code reads it, so its place is unverified. Slowing Potency comes after the limits.

13. The base maximum of Shock magnitude is 50. No table states it: it is derived. The stat `shock_maximum_magnitude_is_60%` adds 10 to the maximum (0x27cba80), so
   60 - 10 = 50. The flag of Voltaxic Rift adds 40 in the same place. Each flag counts once,
   whatever the number of its sources.
14. A map boss's final Ailment Threshold and the difficulty's final Poise Threshold are declared (`Scenario.threshold_more`, `poise_more`), 0 by default. The client reads
   both; `MonsterMapBossDifficulty` holds 0 at all 90 levels, and no table holds `from_difficulty_life_and_poise_+%_final`. The difficulty's one raises the bar but not
   the threshold the share is taken of (0x2643e10).
15. A Unique enemy with several players stays Primed at 70 percent. The executable raises it for some monsters by a component that is not identified (0x221a2f0).

## Client executable (searched)

Method: `docs/specs/client-executable.md` (#339). Steam build 27491293, RVAs from image base 0x140000000. Only the functions a rule above rests on:

| Rule | Function |
|---|---|
| The constants are read through an accessor and a field offset, which an earlier scan missed | 0x2b19330 |
| Points of a hit: `share x threshold x scale / ((1 + flat / threshold) x (1 + sum of the list) x (1 + increases) x (1 + final))`, divisor at least 0.01 | 0x221b000 |
| Order freeze, electrocute, heavy stun, pin; a bar is skipped while its state is held; the share is decoded from one byte | 0x221a610 |
| Freeze stores its modifier in the target's list, and so do Electrocute, Heavy Stun and Pin | 0x221b530, 0x221b880, 0x221b140, 0x221bcf0 |
| Electrocute duration (choice 6) | 0x221b880, 0x2223d00 |
| Whole-number thresholds: level row x percent cut, rarity rounded, difficulty and players rounded | 0x282b9b0, 0x2643be0, 0x2643e10 |
| (1 + increased) x (1 + more) for chance, magnitude, duration, buildup | 0x2812510, 0x281f0a0, 0x281ef40, 0x27e76d0 |
| Modifiers before the limits of a Chill | 0x28151d0 |
| The share byte | 0x2208ce0 |
| Primed percent by rarity | 0x221a2f0 |
| Maximum of Shock and of Chill | 0x27cba80, 0x27cb9c0 |
| Two Chills multiply | 0x2793b70 |
| Player's Ailment Threshold | 0x2643120 |
| Increased damage taken from Shock is summed with the other increases | 0x276ec80 |

Not in the client in a readable form (searched, dump and executable): how the server makes and rounds a hit's share, a reader of `ElectrocuteDuration`,
`ElectrocuteDurationPlayer`, `hit_damage_electrocute_multiplier_+%`, `can_apply_additional_shock`, `can_apply_additional_chill`, `freeze_consumptions_+` and
`base_consume_enemy_*_on_hit`: the server applies them. The engine follows their text. `python scripts/check_elemental_score.py --readers <stat_index.sqlite>` repeats
the search for the stats in the index of the executable (#374). `chills_from_your_hits_cause_shattering` has no reader and no number: Shatter
is an effect on death and changes no score, so it stays missing.

## Oracle

The oracle runs the PoB 0.26.0 (2e216b1) headless engine (`Pob2Engine` on `runs/p12-dev`, never the MCP server) with a lightning skill (Arc) and a cold
skill (Frostbolt) and one mod line per row on an amulet, the enemy at level 82 (`scripts/check_elemental_pob.py`). The engine is given PoB's own hit
(per-type pre-mitigation minimum and maximum, crit multiplier and chance, hit chance, speed), so the oracle compares the ailment layer, not the hit.
The oracle has neither the share byte nor whole points, so the script runs the engine with `share_rounding="exact"`.
11 of 12 rows agree to 1e-9 relative:

* shock: base, `shock_chance_+%`, base chance, `ailment_chance_+%`, duration, magnitude, all together: chance on hit, chance on crit, duration, magnitude factor
* freeze: base, buildup increase, ailment chance increase, duration: buildup per hit (percent of the bar) and duration

One row differs by a rule the client states (the engine follows the client; it is not a failure):

* `chill_gate`: the client states a minimum chill of 30 percent (damage at 30 percent of the Ailment Threshold: 21391 at level 82); the oracle's gate is one
  percent of the threshold (713).

The oracle has no rows for shock time on the enemy, chill magnitude from damage, the time to fill, downtime and electrocute buildup (its Electrocute
source list is empty), and the oracle's shock effect (`50 x (damage / threshold) ^ 0.4`) and freeze duration (0.3 to 3 s) breakdown values are not the
client's popup values (20 percent, 4 s): those are not compared.

The Freeze rate is compared in `docs/evidence/TRIGGERS/parity.json` (`coea-fireball-frostbolt-rare-l20`). It was 12 times the oracle's. Three causes: the threshold
modifiers, the rarity's Poise Threshold, and the oracle's enemy, a Unique boss with 938 percent Poise Threshold and not a plain Rare. The rates of each step are in
the evidence README. The oracle runs the same algorithm on the same inputs, so its number checks the arithmetic and is not independent evidence for the rule; the rule comes
from the executable. The rates differ by 0.7 percent (0.0143 against 0.0144): the oracle's hit clock is fixed and counts the hit at the thaw, ours is averaged over its phase.

## Coverage

`scripts/coverage_map.py` (`elemental_claims`): a stat is `modeled` when `score_elemental` consumes it whole for every build it applies to; the reader names the scenario inputs (the enemy's level, rarity and hit). `partial` (`PARTIAL`): the stat also does something
this model does not read (other Slows, Heavy Stun and Pin, the player's side of Ignite), counts for one kind of skill only, counts for some skills only (Consume,
Primed), or has a value the client does not state (a second Shock or Chill). The stats of the build that Ignite, Bleeding and Poison share (`combat.dot_rules.ALSO_ELEMENTAL`) are whole because `score_dot` reads that side: neither score applies the
other's ailments. `modeled_declared` (`CONDITION`, `DECLARED`): the scenario declares a state of the player or the enemy, or the Shock another skill supplies.
`UNMODELLED` stats are not claimed. Aftershocks, shockwaves and Frost Wall belong to the area family (#361): `NOT_SHOCK`. Counts: the evidence README. The score's own coverage (`ElementalScore.coverage`) counts only
the stats that changed a number.

## What remains

* Support gems' own ailment stats (#379), and skills that spread these ailments.
* What a skill gains by consuming other than damage. The hit model refuses the part of Glacial Cascade that consumes Freeze: it takes the damage bonus for a gain of damage
  as extra. The supports that consume a Freeze are refused too (#379).
* Primed enemies: only the skill's own buildup primes them. Three finals of the Primed share have no source (`weaponmaster_*_cull_threshold_+%_final`).
* A Slow on an enemy keeps its fractions; only the Slow on the player is cut to a whole percent.
* Freeze and Electrocute do not share their list with Heavy Stun and Pin yet: the stun model (#345) runs its own bar.
* The rarity and Poise percent of the enemy are declared, not read from an enemy variety.
* The offence side of downtime (a frozen enemy that does not move or evade is not scored as extra damage) and ailment effects in `score_uptime`.
