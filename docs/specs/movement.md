# Movement and travel (#370)

Opt-in: `ClientScorer.score_movement(build, enemy, scenario)`. `score()` and every digest are unchanged. Snapshot `catalog.movement/1`,
model `combat/movement.py`, score `evaluation/movement_score.py`. `from_client(hashes={"movement": ..., "uptime": ..., "conditions": ...})`.

## The score

A route: the target of a stop dies, the next one is `leg_units` away.

`route dps = life / (leg time + fight time + time moving apart)`

* Leg time: the leg travelled as declared (below).
* Fight time: life / community dps. A charge that lands hits takes their damage off the life first; each hit after the first adds one
  attack time to the leg.
* Time moving apart: `fight_units` is a distance that has to be covered during the fight (to dodge, to follow). What the player covers
  while using the skill counts; the rest is walked and deals no damage. Default 0.

The penalty multipliers of the Mobility and Deliberation supports are read from `Build.supports` and, as the hit model refuses those two,
from the scenario's declared supports.

Declared: `leg_units`, `fight_units`, `life` (or the monster life of `Build.enemy_level`), the way to travel, and the
`combat.uptime.Scenario` of the conditions. The report has the walking speed in units and metres per second, the seconds of each part
and `contact_share`, the share of the time spent attacking.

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

Executable, Steam build 27491293, static analysis. `scripts/exe_movement_scan.py` checks that each function loads the stats named here
(`docs/evidence/MOVEMENT/exe-scan.json`).

| Rule | RVA |
|---|---|
| Speed = base_speed x (1 + `movement_velocity_+permyriad` / 10000) x (1 + action speed / 100) x action multiplier, capped by `movement_velocity_cap` when set | 0x1c90130, 0x2200380 |
| The permyriad is the total percent x 100. No movement speed gives -10000. A single modifier replaces the total. "Cannot be modified to below base value" floors at 0 | 0x263d700 |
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
| Blink distance = `blink_travel_distance` units | 0x1cc4bf0 |
| The start of a charge lasts one use: (base time + added time) x time factor. Overrides exist, and none of the three charges has one | 0x1d7b0a0, 0x1d858a0, 0x1d79a30, 0x1c20330 |
| Base time of an attack: `active_skill_base_attack_time_override`, which the level's `AttackTime` also fills, else the weapon's; plus the bear's added time | 0x1d85970, 0x27110c0, 0x2711390, 0x229efd0 |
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

* `run`: walking speed.
* `sprint`: the sprint bonus joins the increases. Refused with "You cannot Sprint".
* `roll`: one roll after another. The last one is cut when the leg ends, but lasts at least until its lock ends; the rest of the leg is
  walked when that is faster.
* `blink` (effect id, level): used when ready if faster than walking the distance it covers, walking in between. Cooldown recovery and
  added uses as in [skill-timing.md](skill-timing.md).
* `charge` (effect id, level): one attack time to start, then the leg at the charge's speed; at least its minimum channel time together.
  `charge_hits` uses of the skill land on the target, scored for this build without supports: the first on arrival, each further one
  after another attack time. With `charge_delivery`, a `combat.delivery.Scenario`, the hits of one use on its primary target count instead
  ([delivery-model.md](delivery-model.md)).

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
8. A blink takes its table cast time, with no cast speed. Uses regained in the fight are ready when the leg starts; those left over from
   the leg before are not counted. Between blinks the player walks at the average speed of walking the whole leg, so a recent kill counts
   for no more than it does on foot.
9. A charge covers at least its minimum channel time, counted from the start of the use. Rampage's extra 650 ms when it also
   shapeshifts, and the damage bonus over distance, are not added.
10. The end of a charge is not counted, so a charge leg comes out too short by up to that much. Shield Charge slows down over 0.47 s and
    Rampage over 0.51 s, at natural speed; Stampede's slam lasts one attack time (0x1d7b0a0, virtual slots +0x188, +0x190 and +0x870).
11. How often one use of a charge can hit one target was not traced, so a leg gives one hit and more cost more uses.
12. Attack speed modifiers shorten the start of a charge where the hit model can time the skill; the report says when they were not read.
    A Rampage takes the base attack time of whatever weapon is in the first slot, without the weapon's local attack speed, and always
    adds the 500 ms. What a shapeshifted character's weapon time is was not traced.
13. Rolls before the last one run their full length. The moving variant of the roll has no lock event of its own in the timeline; the
    standing one's is used.

## Coverage

* `modeled`: increased movement speed, on Low Life, on Full Life, Killed Recently, with Energy Shield, on Full Energy Shield, Dual Wielding,
  per Evasion, the two single modifiers, "less Movement Speed", the armour and base value flags.
* `modeled_declared`: speed per charge (the count is `Build.counts`), and speed in a state the scenario declares (Surrounded, Stealth,
  Bleeding, Cursed, an Ailment, a Mark or Warcry used, Parried, flask or charm effect).
* `partial`: the three skill stats and the penalty stats for moving while using a skill (they need `fight_units`), blink and charge
  numbers, sprint and dodge roll stats (they need that way to travel), while Ignited (needs the elemental ailments snapshot).

## Not modeled

* Charge hits on the real client: the hit model refuses Shield Charge, Stampede and Rampage, so a scenario with `charge_hits` or
  `charge_delivery` is refused for them. Their travel is scored. The rule for hits is covered by tests on the synthetic engine only.
* Dodge rolls of the bear, demon and wyvern forms and of mounts: they have their own animations.
* Slows on the player, action speed, rage, poison and chest terms, movement speed of buffs, forms, mounts and minions.
* Unwavering Stance's halved sprint bonus, and the roll that starts a sprint.
* Penalties while a shield is raised or a weapon is readied (0x26424a0 reads them).
* Leap Slam, Rake, Rending Dash and the other leaps and dashes: their distance rules were not traced. With `open_skills` the hits of Leap Slam,
  Thunderous Leap, Vaulting Impact, Molten Crash, Disengage, Wolf Pounce and Wyvern Devour score, a leap at its longest distance
  (docs/specs/open-skills.md). No route uses that time.
* The cooldown travel skills share: one travel skill per route.
* Socketed stats whose scaled value is a fraction, as in the hit model.
