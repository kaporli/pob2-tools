# Support effects (#379, opt-in)

What the supports of a skill do beyond the hit support catalog (`catalog.hit_supports`, v4): stats that belong to the ailment, elemental
ailment, stun, leech, recovery and delivery models, gem levels, cooldown, extra hits of a use, and buffs an event of the skill gives.

Opt-in: `from_client(..., hashes={..., "support_effects": DIGEST}, round3=True)` (snapshot `catalog.support_effects/2`), then
`ClientScorer.score_supported(build, enemy, Scenario(enemy_level=...))`. `score` and every digest are unchanged; the snapshot adds only its pin.
The result has rule suffix `+supports`. A support the plan cannot read refuses the score and is named. The scorer also needs the hashes "gems",
"ailments", "dot_rules", "elemental", "stun" and "leech" (`from_client` refuses "support_effects" without them): a stat whose reader is missing would
be dropped without a word.

| Module | Holds |
|---|---|
| `catalog/support_effects.py` | the snapshot: type expressions, stats per level, cost and cooldown of every support; the vocabulary; the popup rules |
| `combat/support_effects.py` | the plan: which support applies, what goes where; the hit and state formulas; the coverage claims |
| `combat/support_stats.py` | the support-only stats of the stun score that `combat.crowd_control` does not read |
| `combat/support_pace.py` | a boost of one use for each interval, in whole uses; the uses between pauses for Spectral Projectiles |
| `evaluation/support_score.py` | runs the models and combines them |

## Client data

A stat gets its meaning from the client's own gem wording. `capture` matches every vocabulary entry against the wording and stops when it no
longer says the phrase, so a changed game text cannot keep an old rule. Numbers that supports refer to by name come from `KeywordPopups`:

| Popup | Read |
|---|---|
| Exposure | resistance points, less effect on magic, rare and unique enemies |
| ArcaneSurge | cast speed (its mana regeneration is not applied) |
| VampiricBoost | more physical damage, physical damage leeched as life |
| Mysticism | more spell damage |
| AncestralBoost | more damage; a Strike gets two spirits that Echo it instead |
| Echo | an Echo by a clone (a spirit) deals less damage and is part of the same use |
| Aftershock | same damage as the first impact, Attacks only |
| Cascadable | an Echo of a Cascadable Spell affects the same location again (no loss of damage is stated) |
| Repeat | a repeat makes the use longer; Seal: a use breaks every seal; Recently: its window |

Types come from `GrantedEffects` (allowed, excluded, added type expressions; a type one support adds can let another support the skill).

## What is read

* **Hit rows**: damage gained as extra damage, penetration, critical hits, speed, damage conditions. Rows with a condition apply when the build
  declares it, or by their share of time with `Scenario.uptime`.
* **Gem levels**: added to the skill level before the hit is read; none when `Build.level_final` is set (`score_gems` has added them). The type-limited ones need the type, the counted ones the number of supports.
* **Cooldown**: increased and more recovery; a support that gives the skill a cooldown.
* **Damaging ailments, damage over time, Withered**: `score_dot` (`catalog.dot_rules`) reads them. Its Withered rule is the only one.
* **Shock, Chill, Freeze, Electrocute**: `score_elemental` (`catalog.elemental_ailments`) reads them, each "more" factor once per ailment.
* **Stun, Pin, Daze, Culling Strike**: `score_stun` by the client's functions (`combat.crowd_control`). `combat.support_stats` adds four that it does
  not read (Ruthless, no Heavy Stun, Daze on critical hits, stun threshold while using or channelling), for rows from a support only. The Culling
  Strike has one reader, `crowd_control`, for supports, items and passives; `kill_dps` takes its share and `dps` leaves it out.
* **Leech and recovery**: the survival of the hit score, through `Build.extra_stats`.
* **Extra hits**: Aftershocks, Echoes and the repeats of sealed skills.
* **Buffs**: the share of time comes from the event the wording names (critical hit, Shock, Freeze, Heavy Stun, Ignite, mana spent, bleeding,
  pinned, poisons on the target), computed by the model of that event.
* **Values that change from use to use**: critical hit chance that grows until a critical hit; attack speed for each recent use, then a time
  without the skill.
* **Ancestral Boost**: more damage for a Slam or a fire Spell, two Echoes for a Strike, on one use each interval or on every use. The double effect
  doubles the damage or the number of spirits. The area of effect it adds is not read.
* **Spectral Projectiles**: a second hit of its own damage for each use, when the wait for it is over. The hit rows read the two damage stats.
* **Conditions of a use**: the seconds to stand still are checked against `Scenario.seconds`; the metres to move are walked at `Scenario.move_speed`
  before each use. A build that declares neither is refused, and so is a channelled skill that has to move first: Hit and Run's types allow one, but
  the client data does not tell whether a use is the channel or each of its hits. The hit catalog lets the gains of the second kind wait for a declared
  condition; here the pace stands for it, so the support is read by the plan only.
* **Weapon classes**: a support for some weapon classes needs one of them in the main hand (`WieldableClasses`).
* **Persistent skills**: `Build.reservations` and `Scenario.persistent` give the character the stats their supports name.

## The executable (build 27491293, static analysis)

The rules that the scoring uses, one function address (RVA) for each:

* **"More" chance and magnitude** (0x277f350 for Shock chance; the same shape for the others): the product of (100 + x) / 100 over the final
  stats, minus 1, rounded half away from zero to a whole percent. The supports' stats are inputs of `combined_chance_to_*_+%_final`,
  `virtual_*_effect_+%_final`, `combined_all_damage_over_time_+%_final` and `virtual_hit_damage_stun_multiplier_+%_final`.
* `support_ailment_cooldown_ailment_chance_+%_final` is an input of Ignite, Shock, Bleeding and Poison chance only. Freeze and Electrocute have no chance.
* **Aftershock chance** (0x2800c10): sum of the chances x (100 + trunc(attack duration in ms / 250) x percent) / 100, rounded. The same factor
  multiplies the chances of additional Aftershocks (0x2801280). The quarter seconds are whole, so a little more attack speed can lower the dps:
  from 1.500 to 1.499 seconds per attack the factor loses one step (0.857 to 0.842 hits per second in the case checked). That is the client's
  truncation and is kept; a player at such a step does better with slightly less attack speed.
* **Seal interval** (0x27ca350): (base ms + trunc(percent x (base cast time + total_cast_time_+_ms) / 100)) x 100 / max(100 + frequency, 1).
  The base cast time has no cast speed in it, so cast speed lowers the seals a use finds. Repeats of a use: seals broken x repeats per seal (0x1d82f60).
* **Growing critical damage** (0x27f5d80): per-second value x a whole count, held at the cap. The count is a stat the server sends.
* **Attack speed for each recent use** (0x1d84330): the count of a tracked effect of the skill x the stat, set when a use starts.
* **Ancestral Boost** (damage 0x2825dd0, spirits 0x2825bf0, effect 0x2825780): the game constant (or 2 spirits) x the effect, 2 for a double effect,
  rounded. A Slam gets the damage also when it is a Strike. The boost needs a stored count (0x20bc5d0; every support has one) or a flag (0x1d83e90), and the use
  that takes it starts the interval. A use is boosted once whatever the number of sources.
* **Spectral Projectiles** (0x1cf60f0, 0x23d3e40, 0x23d40b0): each use adds one, starts the wait again and sets the count of fired ones to 0. After the wait one fires, and
  the next after delay x 0.9 ^ (fired before it). Above the most (never more than 10) the oldest is lost.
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
   The cooldown is the one of `score_timing` (`combat.action_timing`): the build's own recovery, added time and added uses count with and without
   the supports, the increases of both add up, each final multiplies, and the percent is rounded once, half away from zero. `without` has the
   build's own cooldown stats too. It is a hit score: to value a support, compare `dps` with the `dps` of the same build scored without it.
2. dps = hit dps x damage taken multiplier (Shock, Electrocute) x (1 - share of time the player is stunned) + damage over time.
   `kill_dps` divides by the life a Culling Strike leaves to deal. The hit dps takes from the stun score the rows that name a Heavy Stunned, Dazed or
   Pinned enemy and the Evasion a Pinned enemy lacks (not with `Scenario.uptime`, which weights conditions itself).
   The survival takes the enemy's hits times `enemy_output_factor` (Heavy Stun, Freeze, Electrocute, Chill), as the stun and elemental scores do.
3. A buff's time share with `n` chances in its duration is `1 - (1 - p)^n`; buffs of different supports are independent, and each joint state
   (at most 6 buffs) is scored whole, so the gains of two buffs add as rows of one hit do.
4. The target stands in the area of every Aftershock and Echo unless `Scenario.overlap` declares the share that hits it. An undeclared one is
   listed in `SupportScore.assumptions` with the dps without them, as are the other things taken in the build's favour. One of those is a loss of a
   support that needs a condition the build does not declare ("in weapon set one"): it is off, and listed with the dps when it holds. A projectile
   is spectral or it is not: with neither declared the hit scored is the skill's own projectile, with the loss it takes, and that is listed.
   The chances of one, two and three additional Aftershocks are separate rolls.
   An Aftershock counts as a full hit for ailments, stun and leech. A repeat, a spirit's Echo and a Spectral Projectile count by their share of the
   damage of a full hit: the ailment, stun and recovery models take one size of hit. That is listed in `assumptions` when the sizes differ.
5. Seals: the interval is a percent of the base cast time (below) and runs on through the uses. A use finds use time / interval seals on average, up to
   the most the skill holds. Partial progress is not lost when a use breaks the seals (listed in `assumptions`).
6. Critical hit chance that grows "each second" is counted in whole seconds since the last critical hit. The shares of uses in each state are a
   renewal: the expected uses in the state between two critical hits.
7. Attack speed for each recent use: a use counts from its start, for the length of Recently. When the limit is reached the skill is unused
   for the time the gem states, and the cycle starts again. A player can also use it slower than he could, under the limit; the best of 41 paces
   counts, so more speed never lowers the dps. The gem counts uses "within four seconds": six uses begun within the window lock the skill, so the
   fastest pace without a lock is five uses in four seconds.
8. Ruthless: the big hit's stun value is averaged over the uses between two of them.
9. Exposure is not added when the build declares it. It takes the popup's less effect for the enemy's rarity.
10. A boost of one use for each interval (Vampiric): the player may wait for it. The best of using the skill without pause (one boosted use in a
    whole number of uses) and waiting for the interval counts. Two such boosts on one skill are refused.
    An Ancestral Boost with another such boost, a second Ancestral Boost or Spectral Projectiles is refused too.
    The Echo of a spirit counts as a hit of its share of damage, as a repeat does, and `Scenario.overlap` declares the share that hits.
    Spectral Projectiles: the best of never pausing and pausing after every n uses until all have fired counts; every one hits the target (listed in
    `assumptions`). A build that declares which projectile hits gets the hit of that one only. The metres to move: the skill is not used on the way.
    A pace of this kind with a value that changes from use to use is refused.
    `SupportScore.pace` is the uses per second against the pace without a pause; `hits_per_use` does not hold it. The rate of the hit score takes the
    pace, so the mana cost per second and the recovery on hit follow it. The pauses of choice 7 do not reach the mana cost (listed).
    For a channelled skill one hit counts as one use for a boost (listed).
11. Fire resistance ignored is 100 penetration (penetration stops at 0).
12. Increased physical damage taken (bleeding or pinned enemies) is its own multiplier, for the share of time of the state.
13. The stun threshold bonus "while using" or "while channelling" is taken to hold all the time the skill is used.
14. Stored uses do not change a steady rate, so added uses are not claimed.

## Refused

What the client does not let a build socket: `gem_levels.socketing`, called once with every skill of the build (six positions, families and
repeats by `support_families`, lineage and single copies, runeforged limits).

**Drawbacks**: a support whose cost no model counts is refused (`catalog.support_effects.DRAWBACKS`: Life, Ward, Glory, charges, Rage, self-inflicted
Daze or Shock, and more). A loss of reach, duration or projectile speed (`SHAPE`) keeps the score but not the rank, unless the delivery model read it.

A support that adds the type Triggered, UsedByProxy, UsedByTotem, HasUsageCondition, Trap, Mine or Meta, or makes the skill unusable by the player:
the score of the skill in the player's hands does not hold. A usage condition is refused unless it is one of the two above. Supports of gems only. Dual wield, a charge
method and a prepared build are refused too.

## Coverage

`scripts/coverage_map.py` takes `combat.support_effects.claim` for each stat of a support that is not refused. `modeled`: the number moves a
score output. `modeled_declared`: it needs a declared input (distance, seconds stationary or channelling, Perfect Timing, Ambushing, an active persistent skill). A stat of a boost or of
Spectral Projectiles is `partial` while a skill its supports can support is refused ("scored for n of m"), counted from the recorded skills. The reason names how many of them score only with the open skills snapshot
(`open_skills`, #391); with one such skill the stat stays partial. The stats of a support that needs a move first are `partial`: channelled skills are refused. `partial`:
the delivery stats (only against declared targets), mana leech and mana recovery (reported; they move a score only when mana is taken before life), life leech, life regeneration and life flask recovery
(they move only the timeline with recovery, and only against enemies 4 to 14 times weaker than the natural one), recovery on kill (a declared kill rate)
and a stat that names a kind of skill the scorer refuses in part ("scored for n of m"). The conditions of hit rows follow the rule of the modifier rows.

`scripts/check_support_effects.py` checks each claim on the real client: the score with the support against the score with that one stat left out, with the
partner it needs (a chance source, damage of another type). `--drawbacks` scores each drawback alone against the same build without the support,
over the build's own cooldown recovery, speed, damage, critical hits, Poison and Bleeding chance and Shock stats: none raises the dps. Only dps, kill dps, hits survived and time to death count, not a changed report.
The result is `docs/evidence/SUPPORTS-379/ablation.json`.

## Not covered

Crossbow reload and bolts, grenades, empowered attacks, combo, Glory, Perfect Timing windows, Infusions, remnants, corpses, Guard, Ward costs,
armour break by supports, Freeze consumed by a skill that cannot freeze, Freeze and Electrocute chances the client states without a buildup rule,
the area of an Ancestral Boost, passives that name Ancestrally Boosted attacks (a declared condition), ground effects, cascades and fissures (they need the distance between areas), and effects on kill. Minion, curse, totem
and trigger supports belong to other models. Whether the server averages chances the way choices 3 to 7 do is not in the client.
