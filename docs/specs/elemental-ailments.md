# Shock, chill, freeze and electrocute (#344, opt-in)

Parent #80, #23; extends the ailment layer of `docs/specs/ailments.md` (#315, #328). With the opt-in
`ClientScorer.score_elemental(build, enemy, scenario)` (`scenario` is a `combat.elemental.Scenario`) the hit score gains the effects of the four
elemental ailments: the damage taken multiplier (shock and the damage electrocuted enemies take), the enemy's action speed (chill), its downtime
(freeze and electrocute) and the enemy's hit rate in the survival numbers. `score()`, `score_ailments()` and every pinned digest are unchanged. The
snapshot `catalog.elemental_ailments/1` exists only when given to `from_client(..., hashes={..., "elemental": H})`; rule id `client-score/1+elemental`.
Evidence: `docs/evidence/elemental-ailments/`. What remains is at the end.

## What is client data

| Item | Source |
|---|---|
| Shock chance: 1 percent per 4 percent of the target's Ailment Threshold dealt as lightning damage | Shock popup; GameConstants `ShockChanceMultiplier` 25 (parsed, a mismatch refuses the snapshot) |
| Shock magnitude 20 percent increased damage taken; 8 seconds (4 on players) | Shock popup; `BaseShockMagnitude` 20, `BaseShockDuration` 8, `BaseShockDurationPlayer` 4 |
| Chill: cold hits chill without a chance; magnitude from the damage over the Ailment Threshold, minimum 30 percent (smaller chills are ignored), default maximum 50; 8 seconds (2 on players) | Chill popup; `ChillEffectMultiplier` 100, `ChillMaxEffect` 50, `BaseChillDuration` 8 |
| Chill effect on the enemy: `action_speed_+%_final_from_chill`; Shock: `base_damage_taken_+%_from_shock` | BuffDefinitions rows `chilled`, `shocked` (merge mode 13) |
| Freeze: cold damage builds Freeze up, 100 percent freezes (the target cannot move or act); 4 seconds (2 on players); consumed 1 more time from Rare and 2 from Unique enemies | Freeze, Frozen popups; `FreezeDuration` 4000/1000, `FreezeDurationPlayer`; rows `frozen` |
| Electrocute: only lightning from skills or effects that allow it builds Electrocution; 5 seconds; same consume counts | Electrocute popup; `ElectrocuteDuration` 5000 (milliseconds, divisor 1) |
| Buildup per hit uses `FreezeDamageScale` 2.1 and `ElectrocuteDamageScale` 1.7 over the monster's Poise Threshold | GameConstants; DefaultMonsterStats `PoiseThreshold` (level 82: 236905). The use of the constants as scale over that column is an engine model choice (below) |
| Primed at 40 percent buildup (Magic 50, Rare 60, Unique 70) | PrimedFreeze, PrimedElectrocution popups |
| Drenched: 50 percent more chance to Shock, 25 percent more Freeze buildup | Drenched popup; `DrenchedShockChanceMultiplier`, `DrenchedFreezeBuildupMultiplier` |
| Modifiers to Ailment Application apply to Shock chance and to Freeze and Electrocution buildup | AilmentApplication popup |
| Electrified Impale explosion: 40 percent of the stored damage, lightning, can electrocute; 800 percent more Electrocution buildup | ElectrifiedImpale popup; `ElectrifiedImpaleAOEMoreElectrocutionBuildup` 800 |
| Slow: 15, 30, 50 percent less effect on Magic, Rare, Unique monsters; 10 percent less per player beyond the first; never below 25 percent of base speed | Slow popup |
| A consumed debuff leaves the enemy immune to it for 1 second | Consume popup |
| Jolt: 5 percent more lightning damage taken for the Electrocute duration | Jolt popup |
| Strongest instance of a debuff applies unless stated | Debuff popup (parsed; the qualifier is required) |
| Ailment Threshold per monster level | DefaultMonsterStats `AilmentThreshold` (level 82: 71303) |
| Stat vocabulary: 43 stats, each must exist in `Stats`, English text kept | `catalog/elemental_ailments.py` `VOCAB` |

## Engine rules (all in exact fractions, `combat/elemental.py`)

* **Shock** per hit: `(lightning damage x ShockChanceMultiplier / threshold + base chance) x (1 + increases) x (more if Drenched)`, capped at 100
  (`always_shock` is 100). Pre-mitigation damage ("dealt", as for ignite). Magnitude `20 x (1 + shock, non-damaging and elemental magnitude increases)`,
  at least `shock_minimum_damage_taken_increase_%`. Time on the enemy: `1 - (1 - p) ^ (hits landing in one duration)`; damage taken multiplier
  `1 + uptime x magnitude`.
* **Chill** per hit: `ChillEffectMultiplier x cold damage / threshold x (1 + increases)`, ignored below 30, at most 50 (the minimum of
  `chill_minimum_slow_%` lifts a smaller chill instead of ignoring it). The strongest chill of the hits in one duration applies (normal and crit hits
  are two classes). Enemy action speed `1 - time-averaged magnitude`.
* **Freeze** per hit: `FreezeDamageScale x cold damage / (Poise Threshold) x 100` percent of the bar, times `1 + (freeze buildup + ailment chance
  increases)`, times the final more multipliers and Drenched. The bar fills in `ceil(100 / buildup per hit)` hits; then the target is frozen for
  `4 s x (1 + freeze duration increases)`. Downtime `duration / (duration + time to fill)`.
* **Electrocute**: the same with 1.7, 5 seconds and only the damage that `all_damage_can_electrocute` or `base_lightning_damage_can_electrocute`
  allows; `Scenario.impale_explosions` adds explosions per second (40 percent of the stored damage, 800 percent more buildup), then the bar fills
  continuously. Electrocuted enemies take `electrocuted_enemy_damage_taken_+%` for the share of time they are electrocuted.
* **Effects**: damage taken multiplier = shock x electrocute; downtime = `1 - (1 - freeze) x (1 - electrocute)` (independent); enemy output factor
  = `(1 - downtime) x action speed`. The score's `dps` is the hit `dps x damage taken multiplier`. In the survival numbers the enemy hit rate is
  multiplied by the output factor (`ElementalScore.survival`: time to death and survives, the community values beside them).

## Model choices (#135)

Not client values; each is a choice of the engine:

1. Buildup per hit is `scale x damage / PoiseThreshold x 100`. **The client does not settle the bar.** The AilmentThreshold popup only says a higher
   Ailment Threshold lowers Freeze and Electrocute buildup; the Freeze and Electrocute Threshold popups say only that the threshold sets the buildup
   needed. No readable table or code says which monster column is the base. The engine takes `DefaultMonsterStats.PoiseThreshold` because it is the column
   the oracle's freeze rows agree with (PoB's table equals it at all 100 levels); that is the only support. `FreezeThresholdModifier` and
   `ElectrocuteThresholdModifier` (both 500, the same as the Pin and Heavy Stun ones) are captured and not used: applied as a 500 percent factor they
   would give a bar 5 times the oracle's, and the client states neither their unit nor where they apply (the executable has no reader, below). A threshold
   increase (`Scenario.threshold_inc`) divides both bars; the client holds no rarity value for it. The Ailment Threshold stays the divisor of shock chance
   and chill, as the popups say.
2. Chill magnitude is `ChillEffectMultiplier` percent of the damage over the threshold. The popup states that it depends on the chilling damage over the
   threshold, with the minimum and maximum; the slope is the model's.
3. Hits land at a steady rate; the share of time an ailment is on is `1 - (1 - p) ^ n` with n the hits in one duration (one real power, rounded to 12
   digits). A second Shock or Chill is not modelled.
4. Freeze and electrocute buildup has no decay (the client states none; `FreezeModifierDuration` 14 s and `ElectrocuteModifierDuration` 15 s are
   read, their use is not stated), the bar fills in whole hits, and buildup while the ailment is on is not counted. No immunity window after a freeze
   is applied (no default for `freeze_prevention_ms_when_frozen` in the client files searched).
5. `freeze_buildup_+%_if_chilled` counts for the share of time the target is chilled by the build's own hits. Increases to ailment application are added
   to the freeze or electrocute buildup increases (the popup names them; whether they add or multiply is not stated).
6. Freeze and electrocute downtime are independent; chill slows only while the enemy acts.
7. Enemy rarity and players (`Scenario.rarity`, `players`) are declared: the enemy profile holds no rarity. The Slow popup's rules are applied to chill, the
   only action-speed reduction modelled: 15, 30 and 50 percent less slow effect on Magic, Rare and Unique monsters, 10 percent less for each player beyond the
   first, and never below 25 percent of base speed (all parsed from the popup).
8. Consume (popup): a debuff the build consumes gives the enemy 1 second of immunity to it. Consumption is declared per ailment
   (`Scenario.consumed`: seconds the ailment lasts before it is consumed); buildup during the immunity is not counted. Without a declaration nothing is consumed.
9. Jolt (popup): each Electrocute applies a Jolt, 5 percent more lightning damage taken for the Electrocute duration; the lightning share of the hit gets it
   for the electrocute time share (`effects["jolt_multiplier"]`). One Jolt per Electrocute is the model's reading of "each Jolt".
10. Elemental stats of the skill's own stat set are not read from the stat sets (the pinned `skill_dot` rows hold none); declare them in `Scenario.stats`.

## Client executable (searched)

The game executable was searched for the formulas (`docs/specs/client-executable.md`, #339; the method: stats by their `Stats` row index, constants by name). Results, Steam
build 27491293, RVAs from image base 0x140000000:

* The constants above are loaded by name in one function (0x2b12d40 on, `FreezeDamageScale` stored at 0x4d61db8, `ShockChanceMultiplier` at 0x4d61dfc,
  `ChillMaxEffect` at 0x4d61e14, `ElectrifiedImpaleAOEMoreElectrocutionBuildup` at 0x4d61e94) and have **no reader outside that loader** (searched
  rip-relative references to the block). The hit-to-ailment formulas are therefore not in the client: not client-side, as for the evade and deflect
  constants. They are model choices above, not values.
* What the client does hold is the composition of the modifiers (the stat registrars), which fix the vocabulary: `virtual_shock_effect_+%` is read from
  `shock_effect_+%`, `lightning_ailment_effect_+%`, `virtual_non_damaging_ailment_effect_+%`, `virtual_elemental_ailment_magnitude_+%` and
  `active_skill_shock_effect_+%_final` (function 0x2788840); the chill equivalent adds `cold_ailment_effect_+%` (0x27883d0); the chill
  minimum is `chill_minimum_slow_%` plus the skill and mastery variants (0x27898a0); the chill maximum overrides are 0x27cb9c0; shock chance reads
  `shock_chance_+%`, `virtual_ailment_chance_+%` and `virtual_elemental_ailment_chance_+%` (0x277ef50) and `ailment_chance_+%` feeds the ailment chance
  (0x2801960); the freeze and electrocute thresholds read `virtual_ailment_threshold_+%` (0x27e86f0, 0x27e8b40); and the character sheet's chill estimate
  (0x2815010) multiplies `(1 + chill effect) x (1 + chill effect final) x (1 + non-damaging ailment effect final)`.
* Not in the client in a readable form (searched, dump and executable): the base maximum of Shock magnitude (`shock_maximum_magnitude_+` has no base),
  the effect of a second Shock or Chill (buffs `additional_shock` and `additional_chill` exist; their value is in no table), the buildup decay and the
  per-rarity Poise Threshold.

## Oracle

The oracle runs the PoB 0.26.0 (2e216b1) headless engine (`Pob2Engine` on `runs/p12-dev`, never the MCP server) with a lightning skill (Arc) and a cold
skill (Frostbolt) and one mod line per row on an amulet, the enemy at level 82 (`scripts/check_elemental_pob.py`). The engine is given PoB's own hit
(per-type pre-mitigation minimum and maximum, crit multiplier and chance, hit chance, speed), so the oracle compares the ailment layer, not the hit.
10 of 12 rows agree to 1e-9 relative:

* shock: base, `shock_chance_+%`, base chance, `ailment_chance_+%`, duration, magnitude, all together: chance on hit, chance on crit, duration, magnitude factor
* freeze: base, buildup increase, duration: buildup per hit (percent of the bar) and duration

Two rows differ, each by a rule the client states (the engine follows the client; they are not failures):

* `freeze_ailment_chance_increase`: the AilmentApplication popup says modifiers to Ailment Application apply to Freeze buildup; the oracle leaves them out.
* `chill_gate`: the client states a minimum chill of 30 percent (damage at 30 percent of the Ailment Threshold: 21391 at level 82); the oracle's gate is one
  percent of the threshold (713).

The oracle has no rows for shock time on the enemy, chill magnitude from damage, the time to fill, downtime and electrocute buildup (its Electrocute
source list is empty), and the oracle's shock effect (`50 x (damage / threshold) ^ 0.4`) and freeze duration (0.3 to 3 s) breakdown values are not the
client's popup values (20 percent, 4 s): those are not compared.

## Coverage

The coverage map (`scripts/coverage_map.py`, `elemental_claims`) counts a stat of the vocabulary as modeled because `score_elemental` consumes it; the
stats the client names and the model does not read (`UNMODELLED`) are not claimed. Before and after on the same cache: overall 19.14 to 20.16 percent
(modeled 5524 to 5819), mods 26.13 to 27.11, passives 17.78 to 20.24, skills 10.02 to 10.09, balanced 15.94 to 16.81; the family "shock, freeze, chill and
electrocute" 0.65 to 25.82 percent (7 to 276 of 1069 units). The score's own coverage (`ElementalScore.coverage`) counts the stats read, as `AilmentScore` does.

## What remains

* Conditional shock, chill and freeze stats (on crit, while, vs, per charge), `chance_to_electrocute_instead_on_shock_%`, always-freeze and freeze on full
  life, ailments on the player (avoid, threshold from life and energy shield), brittle, sap, scorch, hinder and the skills that consume or spread these
  ailments, and the skills' own ailment stat sets (declare them in `Scenario.stats`).
* A second Shock or Chill, a maximum Shock magnitude, buildup decay and the time after a freeze before the next one, the monster rarity thresholds:
  not stated by the client.
* The offence side of downtime (a frozen enemy that is not attacking is not scored as extra damage) and ailment effects in `score_uptime`.
