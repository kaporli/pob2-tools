# Movement and travel (#370)

Opt-in: `ClientScorer.score_movement(build, enemy, scenario)`. `score()` and every digest are unchanged. Snapshot `catalog.movement/2`,
model `combat/movement.py`, slows `combat/action_speed.py`, score `evaluation/movement_score.py`. `from_client(hashes={"movement": ..., "uptime": ..., "conditions": ...})`.

## The score

A route: the target of a stop dies, the next one is `leg_units` away.

`route dps = life / (leg time + fight time + time moving apart)`

* Leg time: the leg travelled as declared (below).
* Fight time: life / community dps, times the damage rate the slows leave. A charge or leap that lands hits takes their damage off the life first; each hit after the first adds one
  attack time to the leg.
* Time moving apart: `fight_units` is a distance that has to be covered during the fight (to dodge, to follow). What the player covers
  while using the skill counts; the rest is walked and deals no damage. Default 0. Between two uses of a skill that places an object
  (`docs/specs/open-skills.md`) the player walks, also when the skill cannot be used while moving.

The penalty multipliers of the Mobility and Deliberation supports are read from `Build.supports` and, as the hit model refuses those two,
from the scenario's declared supports.

Declared: `leg_units`, `fight_units`, `life` (or the monster life of `Build.enemy_level`), the way to travel, `slows` on the player, a
`form`, `buffs`, and the `combat.uptime.Scenario` of the conditions. The report has the walking speed in units and metres per second, the seconds of each part
`contact_share`, the share of the time spent attacking, and `enemy_hits_per_stop`, the hits the enemy profile lands on
the player during a stop. That last number is report only.

A stat counts as read when the route without that stat has another score. Others are listed as skipped.

## Units

Ten units are one metre: the dodge roll distance texts divide by ten and say "metre", and Character.ot `base_presence_radius` 40 is the
Presence popup's 4 metres.

`Pathfinding.base_speed` 37 is units per second, so 3.7 metres per second. From the executable:

* 0x2200020 prints it as "Base Speed:" next to "Speed:", the walking speed of 0x2200380.
* 0x21fec50 divides a distance in units by that speed to get a time.
* Walking (0x21ff5b0) and the dodge roll (0x1ed7ae0) put their speed in the same field of the mover's request (0x20fb770). The roll's is
  units divided by animation seconds.
* The divisor of 0x1c90130 is the action's time factor (its callers 0x1c902f0, 0x1e97790 and 0x2041460 pass virtual slot +0x7c0). That
  function serves actions that move with their animation, not walking.

## Client rules

Executable, Steam build 27491293, static analysis. `scripts/exe_movement_scan.py` checks that each function loads the stats named here;
the list that pairs functions with stats and the output stay outside the repository.

| Rule | RVA |
|---|---|
| Speed = base_speed x (1 + `movement_velocity_+permyriad` / 10000) x (1 + action speed / 100) x action multiplier, capped by `movement_velocity_cap` when set | 0x1c90130, 0x2200380 |
| The permyriad is the total percent x 100. No movement speed gives -10000. A single modifier replaces the total, final multipliers included. "Cannot be modified to below base value" floors at 0 | 0x263d700 |
| Total = (100 + sum of increases) x (1 + final / 100) - 100, rounded half away from zero. This and the final are 32-bit floats at every step: 70% increased with 35% less gives 10, not 11 | 0x2641cd0 |
| Sum of increases: every "increased Movement Speed" term with its state, per charge, 1% per X Evasion (floor, at most 75), and the sprint bonus | 0x263dc90 |
| Final: product of (100 + x) / 100, the armour penalties as one factor (10000 + sum) / 10000, minus 100, rounded half away from zero | 0x2640f50 |
| "Ignore all Movement Penalties from Armour" skips the armour factor | 0x263dba0 |
| Single modifier: 25 + min(50, floor(Evasion / X)), or min(40, floor(Spirit / 15) x value), plus the sprint bonus; both stats together leave the sprint bonus only | 0x263d1d0, 0x263d4e0 |
| Sprint bonus = `sprint_movement_speed_+%` (50 in Character.ot, plus modifiers), in the sum of increases | 0x263d280, 0x263d370 |
| Dodge roll distance = trunc((base + added) x sqrt(1 + total / 100)) | 0x2822e80, 0x1df6ac0 |
| Dodge roll time factor = 1 / sqrt((1 + roll speed / 100) x (1 + total / 100)) | 0x1df68f0, 0x2643060 |
| Dodge roll time = the length of its animation x the time factor, as the skill has `action_attack_or_cast_time_uses_animation_length`; its table CastTime (750 ms) is not used | 0x1d7b0a0, 0x27ed790 |
| The roll moves at one speed: the distance left over the animation time left | 0x1df5db0, 0x1ed5850, 0x1ed7ae0 |
| Another action can replace an action only before its `lock_cancelling` event starts or after it ends | 0x1d7dff0, 0x1c1da30 |
| Multiplier while using a skill = 1 + F / 100 x (1 + P / 100), clamped to 0..1 | 0x1c21c50, 0x2212690 |
| P = 100 x (1 + sum of penalty increases / 100) x (1 + final / 100) - 100, rounded half away from zero | 0x2641f70, 0x26424a0 |
| The multiplier moves toward its target at the ramp stat / 100 per second; with no ramp it jumps | 0x1c21d20, 0x2213390 |
| The slow ends when the elapsed time reaches the locked share of the action | 0x2214974 |
| At the contact point of an attack the multiplier is set to its goal at once: the full slow before the release, 1 after it. `movement_speed_while_performing_is_not_slowed_on_contact` prevents that; no player skill has it | 0x1d7be90, 0x1d7ca50 |
| The multiplier has two consumers, the start and the release of an action, and both write the walking multiplier of the mover only. The three skill stats change the distance covered while acting, nothing else | 0x2212690, 0x22127f0 |
| Slows of the action speed multiply; the product is one whole percent S | 0x2793450 |
| Slowing Potency P = (100 + sum) x its final multipliers - 100, at least -100. "Unaffected by Slows" gives -100, in its own case while sprinting | 0x27929c0, 0x2792930 |
| Change of the action speed = trunc((100 + P) x S / 100), at least -75; with "cannot be slowed" at least 0 | 0x2793040, 0x2792f10 |
| Slows of the movement speed only (Hinder: 30%) use the same P and the same floor, as one of the final multipliers | 0x2640f50 |
| Action speed sets the play rate of the current animation, so attacks, casts, rolls, blinks and channel starts each take 1 / (1 + action speed) as long. The minimum channel time is divided by it. The cooldown functions do not read it | 0x222edd0, 0x27f8fc0 |
| Unwavering Stance: the sprint bonus is halved and cut to a whole percent | 0x263d370 |
| Use time of a leap = max(minimum use time, (base time + added time x distance / reach) / attack speed) | 0x1d858a0, 0x1d85fa0 |
| Reach of Leap Slam and Molten Crash = 60 x (1 + `base_leap_slam_maximum_distance_+%` / 100) + step, Wolf Pounce 60 + step. No player source of that stat | 0x1d5eee0, 0x1ebba30 |
| Reach of Thunderous Leap and Vaulting Impact = the reach of the weapon (`WeaponTypes.RangeMax`) + `attack_maximum_action_distance_+` + step | 0x1d812f0 |
| Step = `melee_conditional_step_distance`, divided by the attack speed when that is above 1, rounded to a whole unit | 0x1d853e0 |
| Travel cooldown: when a skill of a `CooldownGroup` other than 66 starts its cooldown, every entry of that group gets the same one. Only skills with a cooldown have an entry. The travel skills are group 52 | 0x22a13f0, 0x22a1890, 0x22a1790 |
| Blink distance = `blink_travel_distance` units | 0x1cc4bf0 |
| While a blink is active (`dodge_roll_is_replaced_by_blink`) the dodge key is given the blink instead of the roll. What the key does while the blink recovers was not traced | 0x1ae580 |
| Base time of an attack with both weapons at once = the mean of the hands; else that of the hand in use | 0x1d85970, 0x1d864c0 |
| The start of a charge lasts one use: (base time + added time) x time factor. Overrides exist, and none of the three charges has one | 0x1d7b0a0, 0x1d858a0, 0x1d79a30, 0x1c20330 |
| Base time of an attack: `active_skill_base_attack_time_override`, which the level's `AttackTime` also fills, else the weapon's; plus the additional attack time of the level (Leap Slam and Molten Crash 650 ms, Thunderous Leap 1100, Vaulting Impact 1000, Wolf Pounce 350, the charges 0) and the bear's added time | 0x1d85970, 0x27110c0, 0x2711390, 0x229efd0 |
| Time factor of an attack = 1 / attack speed; `attack_speed_cannot_be_modified` leaves it at 1 | 0x1d860a0, 0x2710510, 0x2710d70 |
| The charge moves from its start event or the end of its start animation, with no acceleration time in the player skills | 0x200cda0, 0x200da90, 0x200cf40, 0x1e81e30, 0x1f25860 |
| Charge speed = the skill's own base speed x (1 + total / 100) x (1 + action speed / 100), same cap (Shield Charge 90, Stampede 70, Rampage 55) | 0x200e760, 0x200c8b0, 0x1f26895 |

Tables: `ArmourTypes.IncreasedMovementSpeed` in hundredths of a percent (body armour -500, -400 or -300; shields -300, -150 or 0). The
ArmourPenalties popup gives the same numbers and calls them "less Movement Speed". `GrantedEffects.CastTime`, cooldown and stored uses of
the blinks: cast 700 ms; cooldown and distance per level. `CooldownNotRecoverDuringActive` stops the cooldown during a use.

Dodge roll animation: `OneRig.amd` gives every `_01` roll on foot (standing, moving, sprinting; the ones Character.act maps to the dodge roll)
a length of 1000 ms, and `base_dodge_roll.atl` ends `lock_cancelling` at 0.8 s. A roll with no bonus covers 46 units in one second.

Attack times of the charges: Shield Charge has its own `AttackTime` of 600 ms, Stampede an override of 270 ms with an attack speed that
cannot be modified, Rampage the weapon's time plus 500 ms at 30% less attack speed. The 500 ms hold outside the bear's standing stance.

## Ways to travel

* `best`, the default: the fastest of `run`, `roll` and `sprint`.
* `run`: walking speed.
* `sprint`: one dodge roll (Tips row 72: holding the dodge roll key sprints), then the sprint bonus joins the increases. Refused with "You
  cannot Sprint".
* `roll`: one roll after another. The last one is cut when the leg ends, but lasts at least until its lock ends; the rest of the leg is
  walked when that is faster.
* `blink` (effect id, level): the number of blinks that makes the leg fastest, none included. An active blink takes the place of the dodge
  roll (0x1ae580) and starts a sprint as the roll does (`Animation` links TeleportForward to TeleportSprintStart). So the player walks to the
  first blink, sprints after it, and never rolls (engine choice 8). With "You cannot Sprint" the rest is walked. `best` is a build without an active blink:
  it can win when no blink is ready at the start of the leg. Cooldown and stored
  uses by the client rules of [action-rules.md](action-rules.md), with the skill's own stats when the action stats snapshot is loaded.
* `charge` (effect id, level): one attack time to start, then the leg at the charge's speed; at least its minimum channel time together.
  `charge_hits` uses of the skill land on the target, scored for this build without supports: the first on arrival, each further one
  after another attack time. The start takes the attack speed of the build and the weapon's local attack speed. With `charge_delivery`, a `combat.delivery.Scenario`, the hits of one use on its primary target count instead
  ([delivery-model.md](delivery-model.md)).
* `leap` (effect id, level): Leap Slam, Molten Crash, Wolf Pounce, Thunderous Leap and Vaulting Impact, the number of leaps
  that makes the leg fastest. The rest goes the fastest way on foot (run, roll or sprint), before or after the leaps; between leaps with a
  cooldown (Wolf Pounce) the player walks. `charge_hits` land after the last leap, so the walk comes before it.
  The route takes only the damage of a use from the hit model. Its own time for the leap follows the same rule
  (`DamageReplay.attack_base_us`), and at full reach both give the same time: 833 + 650 + 500 = 1983 ms for Leap Slam with a plain mace. That is
  33 units per second, slower than walking, so most legs take no leap unless a hit is asked for. Each further hit is one more use, which waits for the cooldown. Other leaps are refused by name.
* `form="werewolf"`: 30% increased movement speed on the leg while not sprinting (Werewolf popup). It neither rolls nor sprints here.
* Every blink, leap and charge is refused without a weapon or shield of the classes its `WeaponRequirements` names, in either hand: a mace for Leap
  Slam and Stampede, a Targe, Tower Shield or Crest Shield for Shield Charge (no Buckler).
* `buffs`: (effect id, level, uptime) of the skills with `base_skill_buff_movement_speed_+%_to_apply` (Bastion of Light 30, Bloodstalker 10).

## Engine choices

1. The route score itself, and all target life dealt at the community dps (no overkill).
2. A condition with an uptime below 1 ([condition-uptime.md](condition-uptime.md)): each state's rounded speed counts for its share of the
   time. Conditions are independent of each other. Charges are those of the damage score: `Build.counts`, and none of the type the skill
   consumes (`Build.charges`), as they are gone while the player moves. A charge count declared differently in the scenario is refused.
3. "Killed Recently" holds for the first four seconds of a leg, because a kill starts it, and not in the fight. A declared kill rate or
   uptime replaces this.
4. The penalties of a body armour and a shield add before the one factor. The executable reads one stat; that both pieces give that same
   stat was not traced.
5. A skill without the locked share stat is slowed for its whole use. A skill without `can_perform_skill_while_moving` covers nothing; one
   with it and no slow stat moves at full speed.
6. The average multiplier is taken once the use cycle repeats, starting from full speed. The ramp runs in real time.
7. A part takes the primary stat set's action movement stats, overlaid by its own.
8. No dodge roll while a blink is active, also when it recovers: the client gives the dodge key the blink, and whether it rolls then was not traced.
   So a forced blink route can lose to `best` when no blink is ready at the start of the leg. A blink takes its table cast time, with no cast speed. Uses regained in the fight are ready when the leg starts; those left over from
   the leg before are not counted. The player picks the moment of the first blink. The seconds of all blinks count against the four of a
   recent kill.
9. A charge covers at least its minimum channel time, counted from the start of the use. Rampage's extra 650 ms when it also
   shapeshifts, and the damage bonus over distance, are not added.
10. The end of a charge is not counted, so a charge leg comes out too short by up to that much. Shield Charge slows down over 0.47 s and
    Rampage over 0.51 s, at natural speed; Stampede's slam lasts one attack time (0x1d7b0a0, virtual slots +0x188, +0x190 and +0x870).
11. How often one use of a charge can hit one target was not traced, so a leg gives one hit and more cost more uses.
12. Attack speed is read for charges and leaps whose damage the hit model refuses too. The report says when the modifiers could not be
    read. Rampage always adds the 500 ms.
13. Slows are declared with an uptime and are independent of each other. Each state counts for its share of the time.
14. The contact point is put at 50% of a use (`contact_percent`), where the lock of most skills ends. The `contact` event of each skill's
    timeline is not mapped to its share of the use.
15. A roll goes farther when none was made in the last four seconds. The player may walk until then, so killing faster never costs score.
16. The buff of a skill counts at its own value, without the effect of buffs on the player.
17. A leap covers its full reach, except the last one. More attack speed can cost time in single steps, because the client divides the step by
    it and rounds (0x1d853e0): 195 units are three leaps of 65 at 111% attack speed, and three of 64 and 3 units on foot at 112%.
18. Rolls before the last one run their full length. The moving variant of the roll has no lock event of its own in the timeline; the
    standing one's is used.

19. A cycle of two weapons is one use of each hand. A slow lengthens the use of each hand, and only the part of a cooldown that is left after
    the longer use is free. The use time of a charge or leap is the mean of the hands that can use it.
20. Under a single modifier (speed from Evasion or Spirit only) slows of the movement speed (Hinder), buffs and forms change nothing, as the
    client's total leaves them out (0x263d700). Slows of the action speed still slow the walk (0x1c90130).

## Coverage

* `modeled`: increased movement speed, on Low Life, on Full Life, Killed Recently, with Energy Shield, on Full Energy Shield, Dual Wielding,
  per Evasion, the two single modifiers, "less Movement Speed", the armour and base value flags, sprint speed, "You cannot
  Sprint". Slowing Potency, "unaffected by Slows" and "Cannot be Slowed": the slows on the player are an input (`Scenario.slows`).
* `modeled_declared`: speed per charge (the count is `Build.counts`), speed in a state the scenario declares (Surrounded, Stealth,
  Bleeding, Cursed, an Ailment, a Mark or Warcry used, Parried, flask or charm effect, an enemy with an Open Weakness), and Slowing Potency
  while you have a Totem.
* `partial`: the three skill stats and the penalty stats for moving while using a skill, until the hit model scores every part of every skill
  that has them. The count comes from the census of refused skills when that is in the repository. The four dodge roll stats: the roll of the forms and mounts is the
  same skill (DodgeRollPlayer, enabled while mounted and with a talisman), so it reads them, and it is not scored. Blink, charge, leap and buff numbers (they need that
  way to travel or that buff), Unwavering Stance (its stun part is not read), while Ignited (needs the elemental ailments snapshot).

## Not modeled

* Hits of a charge on the real client: the hit model refuses Shield Charge, Stampede and Rampage (`docs/evidence/OPEN-SKILLS/census.json`), so a
  scenario with `charge_hits` or `charge_delivery` is refused for them. Their travel is scored. The hits of the five leaps score with `open_skills`
  and one weapon ([open-skills.md](open-skills.md)), and are refused without it.
* Wyvern Devour, Righteous Descent, Disengage, Escape Shot, Wave of Frost, Rake, Rending Dash and other dashes: their time or distance has
  rules of its own that were not traced.
* Dodge rolls of the bear, wolf, demon and wyvern forms and of mounts: they have their own animations. Movement speed of mounts.
* Movement speed of Tailwind; movement speed per 5 Rage, per chest and while poisoned; sprint speed per persistent minion; roll distance while Surrounded; the green
  support gem penalty; penalties while a shield is raised or a weapon is readied (0x26424a0 reads them); Agility.
* Slows from the enemy profile: they are declared, not derived. `score_elemental` applies an enemy Chill to the damage in its own
  score; it is not added here, so no Chill counts twice.
* `support_tangmazu_sprint_speed_+%`: no reference in the executable.
* Two travel skills in one route, where the shared cooldown would matter.
* Socketed stats whose scaled value is a fraction, as in the hit model.
