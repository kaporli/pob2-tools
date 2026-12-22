# Support effects (#379, opt-in)

What the supports of a skill do beyond the hit support catalog (`catalog.hit_supports`, v4): stats that belong to the ailment, elemental
ailment, stun, leech, recovery and delivery models, gem levels, cooldown, extra hits of a use, and buffs an event of the skill gives.

Opt-in: `from_client(..., hashes={..., "support_effects": DIGEST}, round3=True)` (snapshot `catalog.support_effects/1`), then
`ClientScorer.score_supported(build, enemy, Scenario(enemy_level=...))`. `score` and every digest are unchanged; the snapshot adds only its pin.
The result has rule suffix `+supports`. A support the plan cannot read refuses the score and is named.

| Module | Holds |
|---|---|
| `catalog/support_effects.py` | the snapshot: type expressions, stats per level, cost and cooldown of every support; the vocabulary; the popup rules |
| `combat/support_effects.py` | the plan: which support applies, what goes where; the hit and state formulas; the coverage claims |
| `combat/support_stats.py` | the support-only stats inside the ailment, elemental and stun models |
| `evaluation/support_score.py` | runs the models and combines them |

## Client data

A stat gets its meaning from the client's own gem wording. `capture` matches every vocabulary entry against the wording and stops when it no
longer says the phrase, so a changed game text cannot keep an old rule. Numbers that supports refer to by name come from `KeywordPopups`:

| Popup | Read |
|---|---|
| Exposure | resistance points, less effect on magic, rare and unique enemies |
| Withered | damage over time taken for each stack, most stacks |
| ArcaneSurge | cast speed (its mana regeneration is not applied) |
| VampiricBoost | more physical damage, physical damage leeched as life |
| Mysticism | more spell damage |
| CullingStrike | life share for each rarity |
| Aftershock | same damage as the first impact, Attacks only |
| Echo, Cascadable | an Echo affects the same location again |
| Repeat | a repeat makes the use longer; Seal: a use breaks every seal; Recently: its window |

Types come from `GrantedEffects` (allowed, excluded, added type expressions; a type one support adds can let another support the skill).

## What is read

* **Hit rows**: damage gained as extra damage, penetration, critical hits, speed, damage conditions. Rows with a condition apply when the build
  declares it, or by their share of time with `Scenario.uptime`.
* **Gem levels**: added to the skill level before the hit is read. The type-limited ones need the type, the counted ones the number of supports.
* **Cooldown**: increased and more recovery; a support that gives the skill a cooldown.
* **Ailments, elemental ailments, stun, leech**: the stats that nodes and items also have go to those models under their own id. The support-only
  stats (more magnitude, duration, chance and buildup, "cannot", bleeding instead of poison) are read by `combat.support_stats`, for rows from
  a support only.
* **Extra hits**: Aftershocks, Echoes and the repeats of sealed skills.
* **Buffs**: the share of time comes from the event the wording names (critical hit, Shock, Freeze, Heavy Stun, Ignite, mana spent, bleeding,
  pinned, poisons on the target), computed by the model of that event.
* **Values that change from use to use**: critical hit chance that grows until a critical hit; attack speed for each recent use, then a time
  without the skill.
* **Persistent skills**: `Build.reservations` and `Scenario.persistent` give the character the stats their supports name.

## The executable (build 27491293, static analysis)

The rules that the scoring uses, one function address (RVA) for each:

* **"More" chance and magnitude** (0x277f350 for Shock chance; the same shape for the others): the product of (100 + x) / 100 over the final
  stats, minus 1, rounded half away from zero to a whole percent. The supports' stats are inputs of `combined_chance_to_*_+%_final`,
  `virtual_*_effect_+%_final`, `combined_all_damage_over_time_+%_final` and `virtual_hit_damage_stun_multiplier_+%_final`.
* `support_ailment_cooldown_ailment_chance_+%_final` is an input of Ignite, Shock, Bleeding and Poison chance only. Freeze and Electrocute have no chance.
* **Aftershock chance** (0x2800c10): sum of the chances x (100 + trunc(attack duration in ms / 250) x percent) / 100, rounded.
* **Seal interval** (0x27ca350): (base ms + trunc(percent x (base cast time + total_cast_time_+_ms) / 100)) x 100 / max(100 + frequency, 1).
  The base cast time has no cast speed in it, so cast speed lowers the seals a use finds. Repeats of a use: seals broken x repeats per seal (0x1d82f60).
* **Growing critical damage** (0x27f5d80): per-second value x a whole count, held at the cap. The count is a stat the server sends.
* **Attack speed for each recent use** (0x1d84330): the count of a tracked effect of the skill x the stat, set when a use starts.
* **Echoes** (0x1dafa90): the stat's number is added to the times the area is hit; echoes for each broken seal are added the same way.
* **Bleeding instead of poison, and the reverse** (0x27b88d0): the base chance of the other ailment replaces the ailment's own base chance; its own
  increased and final chance then apply.
* **Ailment magnitude against an enemy with another ailment** (0x2817460): the support's value multiplies the increased part, rounded.
* **Accuracy within 2 metres** (0x2314e40): a multiplier when the squared distance is under 400 (20 units).
* **Arcane Surge** (0x28034e0): the mana to spend is maximum mana x percent / 100, rounded.
* **Not in the client**: the index shows no load, registration or list for 41 of the vocabulary's stats, among them the buffs on Shock, Freeze, Heavy Stun
  and critical hits, Exposure on an ailment, Withered chance and the persistent supports' stats. `scripts/check_support_stats_exe.py` repeats
  the search from a local stat index; its output holds client addresses and stays out of the repository.
  Their numbers and wording are client data; that the server applies them as worded is an assumption.

## Model choices

1. Each "more" stat multiplies on its own. The client rounds the product of all of them to a whole percent; the score keeps the product.
   The recovery percent is rounded down to a whole number.
2. dps = hit dps x damage taken multiplier (Shock, Electrocute) x (1 - share of time the player is stunned) + damage over time.
   `kill_dps` divides by the life a Culling Strike leaves to deal.
   The survival takes the enemy's hits times `enemy_output_factor` (Heavy Stun, Freeze, Electrocute, Chill), as the stun and elemental scores do.
3. A buff's time share with `n` chances in its duration is `1 - (1 - p)^n`; buffs of different supports multiply as if independent.
4. The target stands in the area of every Aftershock and Echo. The chances of one, two and three additional Aftershocks are separate rolls.
   An Aftershock counts as a full hit for ailments, stun and leech, but a repeat counts as a hit of its share of damage.
5. Seals: the interval is a percent of the base cast time (below) and runs on through the uses. A use finds use time / interval seals on average, up to
   the most the skill holds. Partial progress is not lost when a use breaks the seals.
6. Critical hit chance that grows "each second" is counted in whole seconds since the last critical hit. The shares of uses in each state are a
   renewal: the expected uses in the state between two critical hits.
7. Attack speed for each recent use: a use counts from its start, for the length of Recently. When the limit is reached the skill is unused
   for the time the gem states, and the cycle starts again.
8. Ruthless: the big hit's stun value is averaged over the uses between two of them.
9. Exposure is not added when the build declares it. It takes the popup's less effect for the enemy's rarity.
10. Withered: 1% chance for each step of the enemy's Ailment Threshold dealt as chaos damage, a mean stack count up to the most, applied to
    damage over time only.
11. Fire resistance ignored is 100 penetration (penetration stops at 0).
12. Increased physical damage taken (bleeding or pinned enemies) is its own multiplier, for the share of time of the state.
13. The stun threshold bonus "while using" or "while channelling" is taken to hold all the time the skill is used.
14. Stored uses do not change a steady rate, so added uses are not claimed.

## Refused

A support that adds the type Triggered, UsedByProxy, UsedByTotem, HasUsageCondition, Trap, Mine or Meta, or makes the skill unusable by the player:
the score of the skill in the player's hands does not hold. Supports limited to weapon classes, and supports of gems only. Dual wield, a charge
method and a prepared build are refused too.

## Coverage

`scripts/coverage_map.py` takes `combat.support_effects.claim` for each stat of a support that is not refused. `modeled`: the number moves a
score output. `modeled_declared`: it needs a declared input (distance, seconds stationary or channelling, Perfect Timing, Ambushing). `partial`:
the delivery stats (only against declared targets), the pin stats (they reach the score only through a stat that names pinned enemies) and
recovery on kill (a declared kill rate). The conditions of hit rows follow the rule of the modifier rows.

`scripts/check_support_effects.py` checks each claim on the real client: the score with the support against the score with that one stat left out.
The result is `docs/evidence/SUPPORTS-379/ablation.json`.

## Not covered

Crossbow reload and bolts, grenades, empowered attacks, combo, Glory, Perfect Timing windows, Infusions, remnants, corpses, Guard, Ward costs,
armour break by supports, Freeze consumed by a skill that cannot freeze, Freeze and Electrocute chances the client states without a buildup rule,
spectral projectiles, ground effects, cascades and fissures (they need the distance between areas), and effects on kill. Minion, curse, totem
and trigger supports belong to other models. Whether the server averages chances the way choices 3 to 7 do is not in the client.
