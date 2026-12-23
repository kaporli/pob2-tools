# Refused skills and weapon bases (#391)

The opt-in has the rule suffix `+open`. Census: `scripts/refused_skills.py`, result and counts in `docs/evidence/OPEN-SKILLS/`.

`from_client(hashes={..., "open_skills": <hash>})` loads `catalog.open_skills/2`. Without it every score, rule id and digest is as before, except for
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
| `free` | `GrantedEffects.CostTypes`, `GrantedEffectsPerLevel.CostAmounts` | Effects with no cost type and no cost amount. Skills whose text starts with the `[DNT` mark are left out |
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
7. `MeleeSpearOffHandPlayer` and `MeleeSwordShieldPlayer` are refused. The client tables ask for a spear or a one-handed sword only. No table says
   what the other hand must hold, or which hand hits.
8. `Score.gaps` lists every stat of the scored stat set that the hit does not read. It is a report: it does not lower the coverage.

## Skills

A skill the default refuses is opened by group. With the snapshot every skill must pass the checks below, also one the default takes.

| Group | Opened when | Source |
|---|---|---|
| Talisman | the skill has a bear, wolf or wyvern form. It hits with the worn Talisman. Any Talisman takes any of the three forms: the weapon requirement names the one Talisman class, and no base names a form or grants a skill | `forms`, `talisman_forms` |
| Crossbow | the skill is the shot of an ammunition skill, or the basic attack | `ammo` |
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

### What refuses a use (`skill is not settled`)

What the use needs and no input declares:

| Need | Source |
|---|---|
| Glory, Combo or another state | client type `HasUsageCondition`. Met only by the Frenzy Charges a skill asks for by number |
| a corpse. Wyvern Devour also takes an enemy that can be culled. Not Unearth: its own spikes hit, and corpses only add Minions | client type `TargetsDestructibleCorpses` |
| Ready Stance, a hit of the enemy, two weapons | client types `RequiresReadiedStance`, `ActiveBlock`, `DualWieldOnly` (met by `Build.hands`) |
| an enemy that can be culled, is cursed, has an Ailment or an Impale or took enough damage; a Minion, a Shade, arrows of other skills | the text of 12 skills (`combat.open_skills.STATES`): no type or stat says it |

What the tables leave open: hits again after an interval, a use as long as an animation or a charge, steps of a combo (`statset_index_for_*`),
Bloodstone Lances, a reload bolt by bolt, a shot only while another skill lasts, ice crystals that explode only when damaged or pushed
(`is_ice_crystal_explosion`: Frost Wall, Frozen Locus), and a later stat set, as no table says when it hits. Two later sets are known: the second of
Spear Throw, which takes one Frenzy Charge, and the second of Rolling Slam, the first slam of every use. Its first set deals no damage. The second
slam is refused by its own damage stat against Heavy Stunned enemies, so the score is one slam of the two.

Hits again after an interval: Thunderstorm, Ball Lightning, Orb of Storms and Solar Orb have one rule, by the stat that gives the interval of the
scored hit. The interval and the duration are known (Orb of Storms 4 s, at most 6 hits in 12 s; Solar Orb 1.4 s in 10 s; Thunderstorm 0.35 s in 12 s, with
random strikes; Ball Lightning 0.2 s while it flies past). What is not known is when the first hit comes, how many storm strikes hit one target and how long the ball
stays in reach. One hit per use is no lower bound: the first three allow one object at a time, and a new cast after less than a second replaces it before its
next hit is due.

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
- One use of a shot or a thrown spear is one hit on one target. More projectiles, splits, explosions of later stat sets and grounds are left out.
- The time to take a form is left out: it is spent once.
- Extra damage in a state (Twister on elemental ground, Electrocuting Arrow on a target with its debuff) is left out and is an unread `skill:<id>` unit.

## Not modeled

- What consumed Frenzy Charges add to the skill, and how the build gains them (docs/specs/charge-skills.md).
- Dodge rolls and moves that reload a crossbow, and a cooldown shared with a second skill.
- Lucky physical damage in the ailment and stun scores: they use the plain range.
- Damage stats of a skill that only `gaps` shows, such as more damage at a distance (Rake) or in the first half second of a hazard (Spearfield).
