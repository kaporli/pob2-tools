# Refused skills and weapon bases (#391)

The opt-in has the rule suffix `+open`. Census: `scripts/refused_skills.py`, result and counts in `docs/evidence/OPEN-SKILLS/`.

`from_client(hashes={..., "open_skills": <hash>})` loads `catalog.open_skills/4`. Without it every score, rule id and digest is as before, except for
the next section.

## Default: a stat set that deals no damage

`catalog.no_damage` lists the stat sets with `base_deal_no_damage` (client `deal_no_damage`, 0x2703bc0). `ClientScorer` refuses such a set, and
the reason names the sets of the skill without the flag. It does not switch to another set: the caller picks it with `Build.part`. Before this,
the hit took the weapon damage for it.

- The flag is only in `GrantedEffectStatSets.ImplicitStats`. A flag in a constant, a level row, a gem quality or a support stops the capture.
- A later set has the flag of the primary set unless its `IgnoredStats` name it.
- The list is read from the client on each `from_client` call and must be of the same Steam build as the damage snapshot. It is not in `pins`:
  a pin would change the digest of every score, and the list can only refuse.
- A hit from a declared base damage (Dreamer's Wrath) is not checked: its damage does not come from the stat set.

## Snapshot

| Field | Source | Meaning |
|---|---|---|
| `display_only` | `Mods`, `ModFamily`, `BaseItemTypes.Implicit_Mods`, `WeaponTypes`, `ModGrantedSkills` | Weapon implicits with no stat, no granted effect, no granted skill and only the family `DisplayOnlyCharacterSkill`. They print the skill the class gives. A weapon implicit without stats that does not fit this stops the capture |
| `skills` | `GemEffects`, `GrantedEffects`, `GrantedEffectStatSets`, `GrantedEffectStatSetsPerLevel` | The stat ids of every stat set of every non-support gem effect, with the ids a later set ignores |
| `lucky_rolls` | `KeywordPopups.Lucky` | 2. The wording is pinned by hash |
| `values` | the stat set tables | The constant and the value per level of the stats the use time, the bolts and the needs are read from |
| `ammo` | `GemEffects` | {crossbow shot: the ammunition skill of the same gem effect} |
| `reload_ms` | `WeaponTypes.ReloadTime` | The reload time of each crossbow base |
| `values` of the delayed blasts | the stat set tables | The detonation time of every skill that has one, and the limit of Earthquake, Explosive Spear and Frost Bomb (`FUSES`) |
| `free` | `GrantedEffects.CostTypes`, `GrantedEffectsPerLevel.CostAmounts` | Effects with no cost type and no cost amount. Skills whose text starts with the `[DNT` mark are left out |
| `grenades` | `ActiveSkillTypes` | Effects of the type Grenade that are neither ammunition nor its shot |
| `combos` | `GrantedEffects.Animation`, the animation controllers of the player (on foot, werewolf), the `statset_index_for_*` stats | {skill: the stat set number of each step} |
| `forms`, `talisman_forms` | `ActiveSkills`, `CharacterShapeShiftBasicSkills` | The form of a skill, and the forms that attack with the Talisman: bear, wolf, wyvern |

## Rules

1. Display-only implicits are skipped. They refused every spear base and most one-handed swords (`SpearImplicitDisplaySpearThrow1`,
   `SwordImplicitDisplayOffHandParry1`).
2. An implicit stat that the default hit skips (`implicits._NEUTRAL`: sockets, weapon range, ...) is skipped the same way, without a row. A base
   that is ranked by default stays ranked.
3. An implicit stat that leaves the hits of a use as they are (`combat.open_skills.BASE_STATS`) is skipped and listed in `Score.refused` as
   `base:<base id>` with what is left out. It counts as an unread unit, so it lowers the coverage.
4. Any other stat that is not read keeps the base refused. That includes stats that add hits: the ancestral boost of Strikes and the repeated
   Final Strike.
5. `physical_damage_is_lucky`: the mean of the physical part is `min + (max - min) * 2/3`.
6. A base damage type that starts at 0 is kept (one spear deals 0 to 133 Lightning).
7. `MeleeSpearOffHandPlayer` and `MeleeSwordShieldPlayer` are refused outside the standard mode. The client tables ask for a spear or a one-handed sword
   only, not what the other hand must hold. In the standard mode the hand with the listed class hits ([weapon-needs.md](weapon-needs.md)).
8. `Score.gaps` lists every stat of the scored stat set that the hit does not read. It is a report: it does not lower the coverage.

## Skills

A skill the default refuses is opened by group. With the snapshot every skill must pass the checks below, also one the default takes.

| Group | Opened when | Source |
|---|---|---|
| Talisman | the skill has a bear, wolf or wyvern form. It hits with the worn Talisman. Any Talisman takes any of the three forms: the weapon requirement names the one Talisman class, and no base names a form or grants a skill | `forms`, `talisman_forms` |
| Crossbow | the skill is the shot of an ammunition skill, or the basic attack | `ammo` |
| Grenade | the skill is thrown with the crossbow. No reload: it uses no bolt | `grenades` |
| Any Martial Weapon | the worn weapon is one of the classes the requirement lists, as for every other list | the requirement row |
| Combo | the steps and their stat sets are known (see Combos) | `combos` |
| Hits of a placed object | the skill is Solar Orb or Batwing Brume (see Hits of a placed object) | `catalog.open_skills.PULSES` |
| Optional Power Charge | Wyvern Rend and Falling Thunder consume Power Charges if there are any, for a buff or for another hit. Scored without | the text of the two skills |
| No cost | the client lists no cost type and no amount. An amount without a type, or the reverse, stays refused | `free` |
| Cooldown group | the skill shares its cooldown with others. One skill is scored, so the group is its own | `GrantedEffectsPerLevel.CooldownGroup` |
| Frenzy Charges | the caller passes `Build.charges` | `ActiveSkillTypes`, `active_skill_requires_X_frenzy_charges` |
| Stat that looks like a conversion | it converts no hit damage, or it only adds damage in a state (then the hit without it is scored) | the stat sets |

Use time of an opened skill, in this order:

1. The base attack time is the weapon's or the skill's own (0x27110c0). The level row's additional attack time (also beside the skill's own time),
   the time a bear skill adds in its stance and the time a leap adds by distance (0x1d85fa0) join it. All of it is divided by the attack speed.
   `DamageReplay.attack_base_us` is the one source of this sum, also for the route of [movement.md](movement.md).
   `supplementary_stat_container_attack_speed_+%_final` is one more final multiplier of the attack speed of its stat set, with no condition
   (0x270e500). It marks no combo: Charged Slash has +15 and Earthrend +10 on the first set.
2. `skill_minimum_use_time_ms` is the shortest time after speed (0x2759d80). A use by a totem does not take it.
3. A crossbow shot adds `reload time / bolts per reload`. The bolts are the ammunition skill's and the base's (0x27da710). The reload time
   (0x2711b30, base 0x27118d0) is divided by the attack speed multiplier (0x2711c30) and the ammunition's own reload speed (0x2711e30), as a
   whole percent of at least -99, and rounded half away from zero.

Frenzy Charges: a use without the charges the skill needs is refused. The charges are never free: `Score.charges` names them as the caller's
assumption. The bonus the charges give the skill is not scored. Modifiers per Frenzy Charge on the build use the same count,
as for Power Charges ([charge-skills.md](charge-skills.md), choice 3). The build's own maximum is not known where the charges are read: a count above the
client's base maximum of 3 is accepted, and `Score.charges` says that the build must raise the maximum.

### Combos (`evaluation/combo_score.py`)

The client picks the stat set of a use from the step of the combo (0x1c18430): the first step takes the primary set, step n the set of its own
stat, the last step the one of `statset_index_for_final_animation_combo_index`. An index above the last set takes the last set. The number of steps is
the number of animations joined in the animation controller of the form the skill is used in.

| Skill | Stat set of each step |
|---|---|
| Ice Strike, Haemorrhage | 1, 1, 2 |
| Tempest Flurry | 1, 1, 2, 3 |
| Primal Strikes, Perforate | 1, 2, 3 |
| Wolf Shred | 1, 1, 2, 2, 2, 3 |
| Shadow Assault | 1, 1, 1 |

- The score is the whole chain: the damage of all steps over the sum of their times. Each step has its own damage and attack speed, and is one hit.
- `Build.part` names any step: the chain is the same.
- Coverage is that of the worst step. `Score.gaps["steps"]` holds the chain.
- Cost, leech and recovery are one report at the uses per second of the chain, with the mean of the steps' hits.
- A report that reads one hit (stun, ailments) gets the weakest step at the rate of the chain: a lower bound.
- `score_timing` and two weapons are refused. The route of the movement score takes the mean time of a step.

### Multiplier of a later stat set

For an attack the client adds the attack damage of a later set to that of the primary set, and takes the primary's away again when the set's row says so
(`UseSetAttackMulti`; 0x21cb160, 0x229ed00). So a set with the flag has its own value, one without it the sum, and one without a value the primary's.
The default takes the own value in all cases, and refuses a set without one. No opened skill needs the sum: their later sets have the flag, no value, or a
primary set without damage. The sum was read in the executable and not checked in the game.

### Hits of a placed object

Solar Orb (0x1eae030) and Batwing Brume (0x1f221c0) hit first after one interval and then after each one while they last. No speed changes the
interval (0x27f9f60). A use gives `duration // interval` hits. A limit says how many last at once, and a new one ends the oldest, so the player
waits for the last hit of that one: one use every `hits x interval / limit`, or slower when the cast or a cooldown takes longer.

- The wait is no use time (`TimedBinding.wait_us`): the action is the cast alone, and in `score_movement` the player walks during the rest.
- The duration is the calculated one: the rows of the build and, in `score_supported`, of the supports by the shared rule of `combat.curses.skill_duration`.
  More duration gives more hits for each cast and the same dps, so it saves Mana and casts. An object that ends before its first hit is refused.
- `Score.gaps["object"]` holds the life, the hits, the rows read, and the rows not read: duration per a count that no input declares, and stats
  that raise the limit (0x27fa350, 0x27629c0).
- A support that repeats the use is refused: its objects count toward the limit.
- A totem is refused: when it uses the skill again, which replaces the object, is not traced. Of the two skills only Solar Orb fits one (Spell Totem).

### Delayed blasts

Some skills leave something that detonates later: Earthquake, Explosive Spear, Pestilent Volley, Frost Bomb and every grenade
(`base_skill_detonation_time`). `combat/blasts.py` has the rules, `evaluation/blast_score.py` the score.

| Rule | Client source |
|---|---|
| The time is the base x (100 + increases) / 100 x (100 + the support's final value) / 100, no factor below 0, rounded half away from zero. Increases: `skill_detonation_time_+%` for all, the `melee_` and `fragment_` ones for those types. Duration modifiers do not change it | 0x2822330, 0x28221e0, the keyword text |
| A grenade also adds `grenade_fuse_duration_+%`, and its increases stop at -99 | 0x2816d70 |
| How many wait at once: the skill's own number plus the limit stats of its kinds, doubled by `skill_has_double_limit`. Frost Bomb also takes the orb stats | 0x2761f10, 0x27614b0, 0x27fbc60, 0x275d7c0 |
| Earthquake at its limit: the slam hits and leaves no new Jagged Ground | 0x1f07830, 0x1f08060 |
| Frost Bomb at its limit: a new bomb removes the oldest, which does not go off | 0x1cec6d0, 0x1cecef0 |
| Explosive Spear at its limit: no reader was found, so the player never throws past it when the explosion is wanted (lower bound) | not found |
| Explosive Spear with a Frenzy Charge explodes at once in place of the delayed blast (stat set 3) | the text of the skill |
| Earthquake with two weapons: the slam and the aftershock each hit with both weapons (a target is handled twice), at the skill's 30% less damage | 0x1f07fd0, 0x15f5140, 0x1d864c0, 0x26b47a0. The aftershock is the slam's own action with the next stat set: 0x1c26160, 0x1c1ee40 |
| The patches that wait are on one list per actor, so both weapons share one limit | 0x1f07830 |
| Pestilent Volley: the knife takes the second stat set as it lands, and the explosion hits with it. No hit of the landing knife was found | 0x1f9ad20, 0x1f9b000 |

A use of Earthquake or Explosive Spear is its own hit and one blast, both on one target, from whichever of the stat sets the build names. A use of
Pestilent Volley is its explosion alone (**inferred**, the lower reading; `open` names the hit of the landing knife as not covered yet). The delay lowers a rate only where a limit binds. The player then takes the better of two ways:

- go on: every use hits, and only `limit / ((n + 1) x use time)` blasts a second go off, n = the whole uses that fit in the delay (for Earthquake;
  none for the others);
- wait: the uses fit in the delay, and `limit / delay` blasts a second go off.

Frost Bomb is only its blast: one use every `delay / limit`, or its cooldown when that is longer. With the client's own numbers the cooldown (6 s) is
longer than the delay (4 s), so the delay counts once cooldown recovery passes 50%.

- A longer delay lowers the score where the limit binds and never raises it. More speed, a shorter delay and a higher limit never lower it (swept).
- `Score.gaps["blast"]`: the delay, the limit, uses and blasts per second, the rows read, and `changes`: whether a limit can make the delay change
  the rate. Grenades and Toxic Growth report the delay with `changes` false.
- Reports that read one hit (Ailments, stun, leech) take the use's own hit at the pace the player keeps: a lower bound.
- A support that repeats the hit (Aftershock, Echo, seals) repeats the use's own hit; the use still counts one blast, and `open` says so. Whether a
  repeat leaves a blast of its own is not covered yet.
- Two weapons (`Build.hands`): the use time is the mean of the two (**model choice**). Earthquake hits with both each time; a skill that alternates counts
  the mean hit of the two. Without the snapshot Earthquake still alternates and reads no 30% less. About 40 other skills have the same two stats and still
  alternate: not covered yet.
- `score_deployed` adds the aftershocks of Earthquake in a totem (`deployed["blast"]`). For another skill that leaves a blast it keeps the
  use's own hit and names the gap. The slam and the
  aftershock do not ask who acts (0x1f07830, 0x1f08060). Whose limit counts was not found, so all totems of the character share one (**model choice**, the
  lower reading). A totem does not wait: `limit / (delay + time between two uses)` blasts a second, a lower bound that more speed never lowers.

### Channels and repeated hits (standard mode)

`catalog.repeats` holds one row per skill, `combat/repeats.py` the rules, `evaluation/repeat_score.py` the score and the report. The rules are on only
in the standard mode (`evaluation/modes.py`); without the snapshot these skills are refused as before. There is one rule per kind, for one target.

| Kind | Skills | Hits and time of a use |
|---|---|---|
| loop | Cyclone, Arctic Cyclone | A loop lasts one use time (0x1d7b0a0) and hits a target once for each contact event of its animation (0x1d53e50, 0x1d567c0, 0x1d546a0). Both have one contact and no start animation, read from the animation's timeline |
| release | Crushing Earth, Gathering Storm, Perfect Squall, Siege of Sands, Siege of Time, Stormhunt, Worldcutter | One hit for each release. The channel lasts the least time the client asks for; then comes the end animation, or the cooldown when that is longer |
| shown | Oil Barrage | The three projectiles of a use, over the attack time the client shows: the use time plus 350% of it for the start (0x2759d80) |
| recast | Orb of Storms | The first bolt comes at once, then one after each interval (0x1cd5b20). A new cast at the limit ends the oldest orb |
| passes | Twister | One hit for each use |

- **Start and end of a channel.** Each is a percent of the use time (0x1d79a30, 0x1d79bb0) times a multiplier in permyriad (0x1c20330, 0x1c203c0), and one
  whole use time when the skill has no percent. A channel has an end only if its animation names one (`Animation.AnimationEnd`): without it the action
  finishes at the release (0x1d79540, 0x1d797e0). The end of Cyclone ignored the attack speed multiplier for two weapons; since client build 27615557
  Cyclone and Arctic Cyclone have no end ([client-build-rules.md](client-build-rules.md)).
- **Share of the window.** A loop channel runs for the whole window of the enemy profile. Its start and end hit nothing, so its loops are
  `(window - start - end) / window` of the uses per second. More attack speed shortens both, so the score rises a little more than the speed.
- **Least time of a release** (0x27f8fc0): `base_minimum_channel_time_ms` plus the lock percent of the base use time. The attack speed divides it only when
  the skill has `channel_start_lock_cancelling_scales_with_attack_speed`. The base is the time before every speed modifier, the gem's own multiplier too; the
  share is cut and the result rounded to whole milliseconds. The clock runs from the start of the use (0x1c16110), so the start animation is part of it, as
  in the 1500 ms of Crushing Earth. With neither stat the client allows the release at once (0x1c1d910, the check both Sieges use). Then the start animation is taken to play out,
  which makes the use longer (Siege of Sands, Siege of Time).
- **Cooldown of a release.** A channel starts its cooldown when it stops (0x1c212b0, 0x1c25860, 0x1c20180), other actions at their start (0x1d7fbd0) or at a
  contact (0x1d7be00). With one stored use the time between two uses is the channel plus the cooldown. More stored uses recharge one after another, so the
  cooldown alone decides.
- **Two weapons.** Each contact of Cyclone hits with both swords (`display_skill_hits_with_both_weapons_when_dual_wielding`, two melee patterns in the
  loop for two swords), at the skill's 35% less attack speed. It takes two swords or a two-handed one: a single one-handed sword is refused.
- **Interval of the orb**: divided by the cast speed and cut to a whole millisecond (0x27c0f80). It ends with its duration or its number of hits (0x1cd4db0,
  0x1cd5d40). A cast is shorter than the interval, so every cast is worth one hit, and the interval, the duration and the number of hits decide
  nothing until a cast takes longer than the interval.
- **Least time in `score_timing`**: the report's `channel` holds the least channel time of the score, from the same function; the cooldown stats change
  the uses.
- **Cost per second**: the build's attack speed, not the skill's own multiplier, scales it when the skill says so (0x27d1bc0). It is in the timing report and
  in `score_mana`. It is paid only while the action channels: until the release, and for a loop until its end animation. The client itself asks for the
  rate times the least channel time, over 60, before a channel starts (0x1c15530, 0x21efb10). The bound use holds the mean over the whole time. Where speed raises the cost per second and does not shorten the least time (Gathering Storm, Stormhunt), a use costs more
  Mana with more speed, so `score_mana` can fall.
- A trigger, a totem and a later stat set do not take these rows: a skill that was refused there still is, one that has a number keeps it with its gap.
  Orb of Storms in a totem has no gap: a new orb fires at once whoever casts it, so each cast is one hit.

Assumptions, each in `Score.gaps["repeats"]["assumes"]` and all **inferred**: the client does not state them.

- The target stays within reach of the channel, and the player channels once for the window.
- The player releases as early as he can, and the end animation plays out. A longer channel adds stages, which the number leaves out.
- All three projectiles of Oil Barrage hit the target (the client text says that several can), and the next use cuts the end animation short, as in the
  time the client shows. Neither was settled: the
  class of the skill allows an early release only for the empowered barrage (0x1c53380), and when the plain one ends its loop is in the animation, which was
  not read. Both only raise the number, so its direction is `unknown`: with one projectile a
  use a third of it is left, and with an end animation of 1000% of the use time that plays out about 31%.
- An enemy is in range when the orb appears.
- The twister of a use passes over the target once. Each use starts a list of the targets it hit (0x1fb0840), which only the twisters of that use share
  (0x1faf8a0, 0x1fafb80). So uses do not take hits from each other, and a second twister of the same use adds none within the interval.

What the number leaves out is `Score.not_covered`:

- `low`: the sand disks and blood waves of Cyclone and Arctic Cyclone, stat sets with damage of their own that need a Ready Stance (no input declares
  one), and what elemental ground adds; the stages, longer channels and perfectly timed releases of the release skills (one of Stormhunt starts no cooldown);
  the later hits of a twister (one target again after 1000 ms, 0x1fafb80).
- `unknown`: Oil Barrage, for the two assumptions above. Left out besides: the projectiles a build adds, a longer hold of its channel (whether the loop fires
  again was not traced) and its empowered barrage with a Power Charge.
- Orb of Storms has no such gap.

Not covered yet:

| Skill | What is missing |
|---|---|
| Fury of the Mountain | each contact sends fissures toward directions not taken yet (0x1f23590, 0x1f239b0, 0x1f24280): how many reach one target |
| Bear Rampage | the loop keeps the time of its animation. Whether movement speed changes it and how Rage prolongs it |
| Incinerate | which call makes its hit, and the fuel it gains from Mana spent on other skills |
| Plasma Blast | the reload between two full charges |
| Ball Lightning, Thunderstorm, Apocalypse, Stormshroud | how often a passing or random strike hits one target |
| Duplicity, Maligaro's Perfection, Blade Vortex, Mounted Charge, Shield Charge, Stampede | the state or the distance the use needs |
| Black Powder Blitz, Fangs of Agnar Divide | the length of an animation as the use time |
| Snipe, Perfect Strike, Supercharged Slam, Flameblast, Volcano, Blade Plunge and other channels the default takes | still one hit for each use time |

### What refuses a use (`skill is not settled`)

What the use needs and no input declares:

| Need | Source |
|---|---|
| Glory, Combo or another state | client type `HasUsageCondition`. Met only by the Frenzy Charges a skill asks for by number |
| a corpse. Wyvern Devour also takes an enemy that can be culled. Not Unearth: its own spikes hit, and corpses only add Minions | client type `TargetsDestructibleCorpses` |
| Ready Stance, a hit of the enemy, two weapons | client types `RequiresReadiedStance`, `ActiveBlock`, `DualWieldOnly` (met by `Build.hands`) |
| an enemy that can be culled, is cursed, has an Ailment or an Impale or took enough damage; a Minion, a Shade, arrows of other skills | the text of 12 skills (`combat.open_skills.STATES`): no type or stat says it |

What the tables leave open: hits again after an interval, a use as long as an animation or a charge, the steps of a combo when their number is not known,
Bloodstone Lances, a reload bolt by bolt, a shot only while another skill lasts, ice crystals that explode only when damaged or pushed
(`is_ice_crystal_explosion`: Frost Wall, Frozen Locus), and a later stat set, as no table says when it hits. Known are the sets of the delayed blasts (above), the second of
Spear Throw, which takes one Frenzy Charge, and the second of Rolling Slam, the first slam of every use. Its first set deals no damage. The second
slam is refused by its own damage stat against Heavy Stunned enemies, so the score is one slam of the two.

Hits again after an interval, by the stat that gives the interval of the scored hit. One hit per use is no lower bound when a new cast replaces the
object before its next hit is due, so without `catalog.repeats` these stay refused:

| Skill | What is not known |
|---|---|
| Orb of Storms, Twister | settled in the standard mode, see Channels and repeated hits |
| Thunderstorm (0.35 s in 12 s) | how many of the random strikes hit one target |
| Ball Lightning (0.2 s) | how long it stays in reach as it flies past |

Only a skill the default refuses is also refused for a channel or for two weapons. The default has rules for both (`channel duration`, `Build.hands`).
A triggered use of a skill the default takes is not checked: its trigger has the rules for when it happens.

A stat set with `display_statset_no_hit_damage` is refused, which holds for the second sets of Gas Arrow and Ethereal Knives.

A later stat set has the stats of the primary set without its `IgnoredStats`, and its own.

`global_always_hit` is not read here: the block score reads it for the scored skill (docs/specs/block.md). `gaps` lists it.

## Model choices

- Opt-in, because the default refuses these bases in the pinned parity set, and three of its rows would change.
- `gaps` is outside the coverage. Counting it would lower the coverage of every skill that is already accepted.
- Lucky physical damage is an unverified approximation. The keyword text says the better of two rolls is used; the client has no reader of this stat
  in the stat index, so its roll is not known. Two assumptions:
  - The roll is continuous. With whole numbers the mean is slightly higher: 60.16 instead of 60 for 38 to 71.
  - The final physical part is lucky, for spells and for the other hand too (the stat is not local). Physical damage converted to another type
    gets no luck.

- A leap is timed at its longest distance and a bear skill from its slower stance. Both take the longer time.
- The reload is a share of every shot, as in a long fight. A short fight that ends before the last bolt is faster.
- Both storms of Batwing Brume hit the target.
- The player uses a placed object again right after its last hit.
- A target stays in the area until the delayed blast goes off.
- One use of a shot, a grenade, a step of a combo or a thrown spear is one hit on one target. More projectiles, splits, explosions of later stat sets and grounds are left out.
- The time to take a form is left out: it is spent once.
- Extra damage in a state (Twister on elemental ground, Electrocuting Arrow on a target with its debuff) is left out and is an unread `skill:<id>` unit.

## Not modeled

- The time the grenades of one attack take (0x1cfc820, 0x1cf4e70) is not in the use time. How `score_delivery` counts them: `delivery-model.md`.
- How many of the 18 small grenades of Cluster Grenade hit one target, the pustules of Toxic Growth, and clouds that explode when something burns or
  detonates in them.
- `score_delivery` counts the targets of one radius for both hits of a use with a delayed blast.
- Channels that are not in `catalog.repeats`. `main_channelling_action_sustains_every_ms` (0x27f95f0, read in 0x1d7f480) gives the time between two hits
  of some of them, but what ends a use differs per skill.
- Costs in Life, Ward or Rage: the default score does not take the drawback, so the skill stays refused.
- What consumed Frenzy Charges add to the skill, and how the build gains them (docs/specs/charge-skills.md).
- Dodge rolls and moves that reload a crossbow, and a cooldown shared with a second skill.
- Lucky physical damage in the ailment and stun scores: they use the plain range.
- Damage stats of a skill that only `gaps` shows, such as more damage at a distance (Rake) or in the first half second of a hazard (Spearfield).
