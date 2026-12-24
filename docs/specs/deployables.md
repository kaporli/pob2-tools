# Totems, ballistae, traps and banners (#333)

Opt-in. Rules `deployables/5` and `banners/3`. Every number comes from the client. Path of Building (PoB) 0.26.0 is an oracle only. Evidence:
`docs/evidence/DEPLOYABLES/`. Code: `catalog/deployables.py` (reader), `combat/deployables.py` (plan), `evaluation/deployed_score.py`
(`ClientScorer.score_deployed`), `combat/banners.py` and `evaluation/banner_score.py` (`ClientScorer.score_banner`),
`combat/effect_duration.py` (the duration rule), `scripts/check_deployables_pob.py` (oracle), `scripts/check_deployables_claims.py` (every
claimed stat scored with and without it), `scripts/trap_rearm_animation.mjs` (rearm times).
Tests: `tests/unit/test_deployables.py`, `tests/unit/test_banners.py`.

## What the client says

* A deployer is an active skill with the type `SummonsTotem` (totems, `TotemsAreBallistae` for ballistae) or `ThrowsTrap`. It deals no
  damage (`base_deal_no_damage`). The skill that does is its child: the effect its gem lists in `GemEffects.AdditionalGrantedEffects`
  (`ShockwaveTotemQuakePlayer`, `SiegeBallistaProjectilePlayer`, `ShrapnelTrapPlayer`, ...).
* Totem: `CastTime` of the deployer (placement), stat set constants `base_totem_duration` (ms), `base_number_of_totems_allowed`.
* A totem is a monster: `ActiveSkills.SkillTotemId` and `SkillTotemVariations` (skin 0) give its `MonsterVarieties` row, whose
  `LifeMultiplier` is 100 (Shockwave, Dark and Flame Effigy, Spell Totem), 65 (ballistae, grenade) or 120 (Ancestral Warrior). The
  deployer's per-level stats give it no resistance up to gem level 12, then 5% to 75% elemental (levels 13 to 20) and 5% to 35% Chaos
  Resistance (levels 14 to 20), constant above 20. None of these monster types has Energy Shield.
* Trap: a hazard thrown with the worn trap tool. `GrantedEffectsPerLevel` gives the throw `Cooldown` and `StoredUses`;
  `GameConstants` gives `TrapBaseLimit` (5), `TrapBaseArmingTimeMs` (400), `TrapBaseExpirationDurationMs` (0, no expiry) and
  `TrapBaseDetectionRadius`. The keyword popup says a trap is a two-handed ranged weapon that cannot attack directly.
* Weapons: the weapon requirement sits on the deployer (Crossbow, Trap, Any Martial Weapon); the child names none and uses it.
* Mines: mine skills exist in the client, but no player gem grants one in build 27491293. `ActiveSkills.SkillMine` holds the same
  untyped default (8, the most common value) on 1426 rows and a typed value on four: `smoke_mine` (1), `cold_projectile_mine` (5),
  `mortar_barrage_mine` (6) and `mine_lightning_explosion` (7). Only `smoke_mine` has `GrantedEffects` rows, and those are monster
  mods (`MonsterModShroudWalker`, `PlayerMonsterModShroudWalker`, ...); no `GemEffects` row registers them. `SkillGemInfo` still lists
  `StormblastMine` rows, and `SupportUnderminePlayer` names a mine; no active skill gem carries them. The search and its result are
  in the snapshot (`mines`, copied to `docs/evidence/DEPLOYABLES/mines.json`).
* Remote spear mines: `ExplosiveSpearPlayer` (a gem) limits its spears with `base_number_of_remote_spear_mines_allowed` (1 at level 1)
  and detonates them after `base_skill_detonation_time` (2500 ms). It is listed in the snapshot (`mines.mine_like`) and not scored:
  it is a charge-consuming attack that needs a charge method.

## Inputs and the opt-in path

`catalog.deployables.captures` builds the /2 input snapshots (#313: the additional effect of a gem is a skill of its own) and makes
them ready for children: a child has no cost components in the client, written here as a Mana component of amount 0 (as the
client writes Firebolt's free cost), and an Attack child gets its deployer's weapon requirement. Digests are their own; the default
snapshots and pinned digests are unchanged. `client_score.from_client(..., deployables=True)` takes the six hashes (`cost`, `timing`,
`profile`, `damage`, `conversions`, `deployables`) and calls `DamageReplay.enable_deployables`, which for the children only:

* lifts the refusal of the deployer's weapon requirement and class (Crossbow, TrapTool; `Any Martial Weapon`), a trap tool's
  display-only implicit mod (`TrapImplicitDisplay...`, no stats) is skipped, and `TrapTool` gets weapon flags (`Trap`, two-handed,
  ranged);
* gives a socketed skill the types the totem adds while the totem uses it (`DamageReplay.deploying`), so supports and modifiers are judged by
  them, and opens the crossbow in the same way for a grenade in a Mortar Cannon. The same skill as a main skill is judged as before;
* lets the timed replay bind a child although its types say it is triggered (`Triggered`, `InbuiltTrigger`, `TriggersOtherSkill`,
  `TotemCastsAlone`).

Two small hooks: `HitRequest.extra_rows` (modifier rows judged with the character's) and `Build.speed_pct`, default unchanged.

## Rules in the client executable

Static analysis of build 27491293, RVAs, no code kept. The functions that read a stat: `python scripts/exe_stat_index.py stat <id>` (the index of #374);
`docs/evidence/DEPLOYABLES/exe-stat-reads.json` holds them for the stats of the first version. "No reference found" means that no code names the
stat: such a stat follows its client text. The searches behind each "no code" here are in `docs/evidence/DEPLOYABLES/README.md`.

| Rule | Where |
|---|---|
| Trap throw recovery = 100 + `base_cooldown_speed_+%` + `placing_traps_cooldown_recovery_+%` (only when the skill throws traps), all summed | 0x2793f50, 0x2794337 |
| Rearm: the trap stores R = `hazard_rearm_surpassing_%_chance` + `trap_rearm_surpassing_%_chance` when it is made. After each trigger it rearms always when R > 99, else on a roll below R; when it rearms, R drops by 100 | 0x1ed1e1a, 0x1ed1150, 0x1ed121e |
| Rearm time: `trap_implicit_trap_rearm_time_override_ms` when the trap has it (Lead and Heavy Trap, 4000 ms). Else the length of the trap model's animation `detonate_nondestructive_01`; 1.25 s (constant at 0x3bd5d14) only for a model without one | 0x1ed11f0, 0x1ed16fb |
| After the rearm time the trap arms again: arming time and hold as after the throw | 0x1ed1760, 0x1ed19e0 |
| Arming time = `TrapBaseArmingTimeMs` x (100 + `trap_arming_duration_+%` + the detonation time increases) / 100, rounded half away from zero, plus `hazards_cant_trigger_x_seconds_after_creation` seconds; at least one tick (1/30 s) | 0x282e8c0, 0x28221e0, 0x1ed1980 |
| A trap goes off at least 1 tick after it is set off, and 6 ticks (0.2 s, constant at 0x3bd56b0) after the player's previous one. New client: one that has rearmed waits for neither (client-build-rules.md) | 0x1ed2320 |
| A trap that will not rearm leaves the limit when it is set off. One that rearms keeps its place. A trap thrown at the limit removes the oldest, which does not go off | 0x1ed2140, 0x1c14e90, 0x2225b10, 0x1ee0c50 |
| Limit of a trap or totem skill = base + the stats of its kind + `base_limit_+` + the `..._skill_limit_+` of its types, x 2 with `skill_has_double_limit`; totems x 2 again with `keystone_ancestral_bond` | 0x276c580, 0x276be50, 0x276c360, 0x275d7c0 |
| Totem duration = (base + added ms) x (100 + V + `totem_duration_+%`) / 100 x F, rounded half away from zero. V: the sum of the skill effect duration increases, at least -99. F: the product of the final multipliers | 0x276b430; V 0x27313e0, F 0x2732510, added 0x2732b30 |
| Ballistae placed at once: with `when_placing_a_ballista_totem_place_totems_equal_to_your_max_totem_count` all of the limit | 0x27c6750 |
| Speed of a totem's skill: `totem_skill_attack_speed_+%` and `ballista_attack_speed_+%` join the attack speed sum, `totem_skill_cast_speed_+%` the cast speed sum | 0x270bb70, 0x2712150 |
| `ascendency_tactician_totem_skill_speed_+%_final` multiplies the speed of a skill used by a totem | 0x2802d80 |
| Totem level: the gem level through `MinionGemLevelScaling` | 0x276bc30 |
| Totem life = `DefaultMonsterStats.AllyLife` at that level x `LifeMultiplier` / 100, cut to a whole number, x (100 + `totem_life_+%`) / 100 x (100 + the support's final) / 100, rounded half away from zero | 0x276e0b0 |
| Speed a totem gains with age: percent per second x the age in seconds, cut to a whole number, at most the cap | 0x1d86a00 |
| `banner_duration_+%` joins the skill effect duration sum | 0x27313e0 |
| Placement speed of a totem = 100 + the skill speed increases + `summon_totem_cast_speed_+%`; of a banner the same without the totem stat; both x the final skill speed multipliers | 0x2803ae0, 0x2803c80, 0x28024b0, 0x2802d80 |
| Totem damage increase = `totem_damage_+%` + (Devotion / 10, cut) x the stat per 10 Devotion + curses on the character x the stat per curse + Rage x the stat per Rage. Rage here = Rage x (100 + `rage_effect_+%`) / 100, cut, and 0 with `keystone_druidic_rage` | 0x26ae760, 0x27bdeb0 |
| Spell Totem: `support_spell_totem_cast_speed_+%_final` on the speed; what a totem got from its charges multiplies the damage of its spell, its duration and its life | 0x2713aa0, 0x1d79e40, 0x26b76a0, 0x276b430, 0x26460a0 |
| Charges asked for one placement; none of the skill that takes either kind with `keystone_ancestral_bond` | 0x1c1a6b0 |
| A support with `SupportWeaponRestrictions` takes a skill only when its weapon requirement shares a class with them; a skill without a requirement is let in | 0x2b634f0 |
| Mortar Cannon: 50% less attack speed and 50% less damage of the grenade; the grenade's own cooldown is added to the cannon's (1 s). `grenade_skill_cooldown_speed_+%` joins the recovery sum | 0x270e500, 0x26b76a0, 0x2795240, 0x2793f50 |
| Ancestral Warrior Totem: the limit is fixed (`non_modifiable_totem_limit`, 10); after each use the totem pauses for 50% of the use time | 0x276c360, 0x1c60570, 0x1c606b0, 0x1d858a0 |
| Izaro's Prototype: time between pulses = base x 100 / (100 + cooldown recovery), rounded half away from zero. A pulse sets off each armed trap and hazard near the totem, and adds 100 points of rearm chance, so what it sets off always rearms. Until the totem ends nothing else sets them off | 0x27952e0, 0x1e31d20, 0x23e2f80, 0x1e32080, 0x1ed2320 |

## Model of a deployed skill (`combat/deployables.py`)

* Level: `totem_skill_gem_level_+` or `trap_skill_gem_level_+` and `hazard_skill_gem_level_+` raise the deployer and its child.
* Placement or throw time: the deployer's timing row (cast time for a totem, weapon attack time for a trap) at the declared speed, for a
  totem plus `summon_totem_cast_speed_+%` and `skill_speed_+%`, with the engine's integer ceilings. A trap throw is an attack and does not
  take the totem stat. The skill speed increases that need a state (`skill_speed_+%_...`, `mark_use_speed_+%`) are listed in `unapplied`; the
  final multipliers of skill speed come from supports and recent actions and are not read.
* Totem limit: the base is `base_number_of_totems_allowed`. The kind's stats are `number_of_additional_totems_allowed`,
  `additional_ballista_totems_allowed` (ballistae), `additional_melee_attacking_totems_allowed` (Shockwave Totem) and
  `additional_attacking_totems_allowed` (both); `number_of_totems_allowed_is_1` sets the limit to 1. A trap's base is `TrapBaseLimit`, its
  stats `base_number_of_traps_allowed` and `number_of_additional_traps_allowed`.
* Duration: the stat lists and the arithmetic are those of `combat.curses` (#368), shared through `combat/effect_duration.py`; the result is
  rounded to a millisecond, with no tick. The plan lists every duration row it does not read in `unapplied`, with the reason: the terms
  per Strength, Intelligence, Tribute, charge or Frozen enemy without their count in `Scenario.counts`, and those that need a state
  (`effect_duration.NOT_READ`). A support that admits only the deployed skill does not change its deployer's limit or duration.
* Totem damage per 10 Devotion uses the Devotion of the build; per Rage and per curse on the character needs its count in `Scenario.counts`
  (`rage`, `curses_on_self`) and is listed in `unapplied` without it. The effect of the Rage is `combat.rage.effective`, as for the Attack damage of Rage. `totem_damage_+%_if_havent_summoned_totem_in_past_2_seconds` is read by
  the client too, but no mod, passive or skill gives it.
* Speed of a totem's skill: INC rows judged with the build's own increases, the attack stats for a child that is an Attack and the cast
  stats for one that is not; the per active totem stats count the whole totems kept up; the multipliers are MORE rows.
* Escalating Totems: the speed a totem gains per second of its life up to a cap, as the average over its lifetime, cut to a whole percent.
* Rearm time without the override: 233 ms for every trap model but two (the Medallion and the Refined Trap, whose model the Masterwork
  Trap shares: 1500 ms) and 233 ms for a trap with legs (`traps_have_legs`), read from the animation files (`trap-rearm.json`). No player
  trap reaches the 1.25 s constant.
* Trap triggers: 1 + R / 100 per trap on average. The first one holds a place of the limit for the arming time and the wait; each further
  one for a tick, the rearm time, the arming time and the wait.
* At the limit the player keeps throwing: a rearming trap is the slower use of a place, and the client lets a new trap replace the oldest
  one. So traps are thrown as fast as the cooldown, the throw time and the limit allow, and rearmed traps get the places that are left.
  Rearm chance therefore never lowers the score. With the limit already filled by thrown traps it adds nothing (`limited_by`: "limit").
* All traps together go off at most 5 times per second (`limited_by`: "trap spacing"). A trap thrown spends a cooldown use (the client says
  so for the extra trap of a support), so traps are thrown at most once per cooldown.
* Damage and crit: the child is scored by the ordinary hit model with the weapon of the deployer. `totem_damage_+%`,
  `ballista_damage_+%`, `trap_damage_+%`, `hazard_damage_+%`, the trap and hazard crit stats and `ballista_critical_damage_+%` are rows
  of the build; supports' `..._damage_+%_final` are MORE rows of the kind that fits.
* The trap tool's implicits (rearm chance and time, limit) are fixed rolls read from the weapon base
  (`DamageReplay.weapon_implicit_stats`); the hit model skips them for the child (`Build.neutral_weapon_stats`).
* While a totem is kept up, the condition "while you have a Totem" holds for the totem's skill.
* A deployable support whose client type lists admit neither the deployer nor its child is refused, and so is Splintering Totem. Support
  stats the model does not read are listed in the plan's `unapplied`.
* Totem DPS = one totem's hit x its rate x totems kept up. Trap DPS = hit x triggers per second.

## Totems with a socketed skill

`score_deployed(..., socketed=deployables.Socketed(skill, level, part))` names the gem in the totem. The supports in the totem's gem are
`Build.supports`. The deployer puts a support of its own on the gem; its client type lists decide what the totem takes, and anything else is
refused:

| Totem | Takes | Of its own |
|---|---|---|
| Spell Totem | a spell that can be used by a totem; no triggered, persistent, meta or cooldown skill | 25% less cast speed |
| Ancestral Warrior Totem | an attack that can be used by a totem, for a two-handed mace (`SupportWeaponRestrictions`, the only such support here); also no channelled one | one use per 150% of the use time |
| Mortar Cannon (a ballista) | a grenade | 50% less attack speed, 50% less damage, 200 points of cooldown recovery on the grenade |
| Bow totem (a ballista; its gem is marked unused in the client) | a ranged attack without a cooldown | |

* The level, the damage and the speed are the socketed skill's, through the ordinary hit and timed models, with the types the support adds.
  `totem_skill_gem_level_+` raises the totem's gem only (engine choice: no code names the stat).
* The totem's own weapon requirement holds: a mace for Ancestral Warrior Totem, a crossbow for Mortar Cannon and the unused bow totem. The bow
  attacks the unused totem admits cannot be used with a crossbow, so it scores none.
* Charges. One Spell Totem costs 3 charges, Power and Endurance in any mix: 20% more damage per Power Charge, 20% more duration and life per
  Endurance Charge. Every mix is scored and the best dps is kept (report `plan["charges"]`). An Ancestral Warrior Totem costs 3 Endurance
  Charges. No code names the stats of the gem per charge, so what they give follows its text; the results on the totem are read by code.
* With `keystone_ancestral_bond` Spell Totem asks for no charges, so none are consumed and it gets no bonus.
* No charges are assumed. `Scenario.charges_per_s` ({"power": x, "endurance": y}) declares how many come per second. Without it the charge model
  gives what the build gains over time (`charge_sources`, a scorer with the `uptime` hash): the mean time to gain the charges of one placement, with
  the client's expiry and maximum (`batches_per_s`). Charges from hits, kills or hits taken depend on what else the character does and have to be
  declared. Without either no totem stands and the dps is 0. Totems are placed at most as often as the charges allow, and the charges are not
  shared with other skills (engine choice). The report names the source (`deployed["charge_supply"]`) and what the totems spend
  (`deployed["charges_per_s"]`).
* Mortar Cannon is placed at most once per 1 s + the grenade's cooldown, both shortened by its cooldown recovery. The cannon throws at the
  grenade's steady rate: attack time or cooldown, the slower. The stored uses of the grenade are an opening burst of each cannon and are not
  scored, which is on the low side.
* An Ancestral Warrior uses the weapon of the character. The client has stats for a weapon of the totem's own, but no player skill gives them
  (`alt_attack_container_main_hand_weapon_*`: only in `StatConvertAltAttackContainer` and descriptions).

## Izaro's Prototype

It has no hit. `socketed` names the trap skill it sets off (level, part and the supports in the trap's gem). Every trap of the limit lies in the
radius of the pulse (engine choice; the radius is 40). While the totem stands the traps go off with the pulses at 30% less damage and enemies do
not set them off; without a totem they are scored as thrown traps. The dps is the two weighted by the share of the time a totem stands, and never
less than not placing the totem (`deployed["placed"]`).

* The first pulse at which a trap is armed again sets it off. The pulses of several totems are evenly spaced, except that a totem which would
  only pulse out of step with the rearming is placed in step with another (engine choice): one more totem never lowers the score.
* The spacing of 0.2 s between the traps of one player holds here too: at most 5 per second.
* More cooldown recovery can lower the rate, and this is the client's rule: a trap that needs 4.4 s to be armed again goes off with every second
  pulse, 5 s at the base interval of 2.5 s and 6.6 s at an interval of 2.2 s. It concerns the Lead and Heavy Trap (4 s to rearm).
* A pulse calls the trigger function of each trap itself (0x23e2f80 calls 0x1ed2320, as the other ways to set off a trap do). So the trap is
  scored as the character's own skill, without totem damage. That is an engine choice: whether the trap takes anything else from the totem was not traced.
* The other hazards the pulse sets off are not scored.

## Declared inputs and model choices (#135)

Of a deployed skill (`deployables.Scenario`):

* `totems`: totems placed, default the limit. Kept up: `min(limit or declared, lifetime x totems per placement / placement time)`; a new
  totem is placed as soon as the placement time allows.
* `wait_us`: the wait for an enemy, default 0; none for `traps_can_be_manually_triggered`.
* `hits_per_second`: how often the enemy's hit lands on one totem, default 0. The totem then loses the expected hit, lowered by its
  resistance (75% at most plus `totem_maximum_all_elemental_resistances_%`) and physical reduction, less its regeneration, and is
  replaced when it dies.
* `totems_near`: allied totems near one supported by Greatwood, default 0.
* `counts`: the attributes, Tribute and charges the duration terms per a count need, and the Rage and curses of the totem damage, default none.
* `charges_per_s`: the charges for totems that cost some, default what the charge model finds, else none. A negative rate is refused.
* `Build.recovery_pct`, the declared cooldown recovery, adds to the build's own: throwing a trap, Mortar Cannon and its grenade, the pulses of Izaro's Prototype.
* Stored uses are an opening burst: reported, not scored. Payment is not scored (unlimited mana), as in `client-score.md`.

## Banners (`combat/banners.py`)

War, Defiance and Dread Banner cost 100 Glory and stand 10 s. The Banner popup: one banner stands at a time.

`score_banner` scores the build with the banner's buff held and without it and weights them over the placement cycle:

* the buff rows and their magnitude are the ones of `skill-buffs.md` (`combat.buffs`, `banner_aura_effect_+%` included);
* the Glory is the resources model's (`resource_score.glory_rate`, `resources.md`): its cost, generation, sources, the chances to keep it, the share given
  back at the end, the loss without a gain, and whether the banner earns Glory while it stands (War Banner does, by a stat of its own). `score_banner` asks it for the build with and without the
  buff, with the time the placement takes and the duration of this banner. `banners.Scenario` hands on `enemies`, `events` and `rares_in_presence`. The
  scorer needs the `resources` hash;
* the next banner is placed when the last one has ended and its Glory is there. `glory_rate` with the buff says how long the Glory takes when the
  character always attacks as under the banner; the time it still takes after the banner has ended is stretched by the ratio of the Glory per second with
  and without the buff (engine choice: the gap is spent without it). Placing takes the banner's cast time, in which the build does not
  attack (engine choice);
* the banner is placed only when the cycle gives more dps than never placing it; the report says `placed` and why not. Defiance and Dread
  Banner change no dps, so by default they are not placed. `banners.Scenario.every_s` declares that the character places one every so many
  seconds, whatever it costs; faster than the Glory and the duration allow is refused;
* the duration follows the general rule above with `banner_duration_+%` in its sum; rows not read are in the report's `unread`;
* `skill_speed_+%` shortens the placement (0x2803c80); the increases that need a state are in `unread`.

## Oracle

`scripts/check_deployables_pob.py` runs PoB 0.26.0 headless (`Pob2Engine` on `runs/p12-dev`) as a check: 15 deployers at levels 1, 10 and 20 with mod and
support variants, 279 scenarios. 159 have an oracle row: 900 compared fields, 0 differences. Compared: the child's average damage, speed
and DPS, totem limit, life and duration, trap throw cooldown, +1 to the level of trap skills, and the effect of placement speed as a ratio
to the base variant. Damage is compared within half a point (PoB rounds each end of a damage range to a whole number; `typed-hit-4.md`).

Not compared, with the reason:

* Placement time and trap limit: PoB uses one base placement time (0.6 s) for every totem and reads a trap limit of 0; the client
  gives a cast time per skill and `TrapBaseLimit`. The client value is used.
* Trap Damage on the deployed trap: PoB does not apply it to the child. No oracle row; the engine applies it.
* Shrapnel Trap damage: PoB gives 6.6 at every level where its own data scales the multiplier; cause unverified, no oracle row.
* Flame Effigy: no PoB skill with this id. Firebolt under Spell Totem and the traps under Izaro's Prototype: PoB lists no such skill.
* Ancestral Warrior Totem: PoB has no pause between two warriors, so the rate is compared without it. Mortar Cannon: PoB gives it 100% of the ally life
  where the client's monster row says 65%; at level 1 PoB's damage is 7% lower on a range of a few points (cause unverified).
* Totem duration: PoB rounds up to 33 ms, the client to a millisecond (0x276b430); compared after PoB's rounding.
* Cooldown recovery of throwing traps: PoB does not apply it to the throw. Speed per summoned totem: PoB does not read the line.
* Null Trap: only the base variant agrees; with an amulet changed in the same process PoB gives a fraction of the damage (cause unverified).

## Why so few units of these families count

1319 units (682 totems, ballistae and banners; 637 traps and mines), 47 of them modeled before this change:

* 870 are stats of skills the map files as a "delivery". 533 of the traps family are grenades and other skills on a fuse
  (`DetonatesAfterTime`, `Detonator`): a skill of that kind files all its stats here. Trap throw skills are filed under totems, because a
  trap carries the `Hazard` type.
* The map lists only the first effect of a gem. The skill a totem or trap uses, and the banner itself (its gem's first effect is the
  reservation), are not in the count, so scoring them adds nothing.
* A mod or passive stat of these families names a totem, a trap, a ballista or a banner. It counts as modeled once every skill of that
  kind is scored with it. The skills that are still refused are named below.

## Coverage claims

`combat.deployables.claims` and `combat.banners.claims`. A stat of a kind of skill is modeled when every skill of that kind in the client is
scored. The claims count them from the client's deployers: 9 of 9 totems, 3 of them ballistae, and 7 of 9 traps. A gem the client marks as unused is
not counted (the bow totem). A new totem in a later build that nothing scores turns the totem stats partial again.

A skill inside a totem that the hit model refuses is a gap of the hit model and leaves the totem stats alone. The reason of each claim names the counts,
read from the survey (`scripts/deployables_socketed_survey.py`, `docs/evidence/DEPLOYABLES/socketed.json`, level 10, one client build): Spell Totem 45 of
71 spells, Ancestral Warrior Totem 7 of 15 attacks, Mortar Cannon 7 of 8 grenades. Izaro's Prototype sets off 7 of 9 traps. The counts are
player skills, with a few that only an ascendancy grants. A stat that names the kind of gem in a totem (attack speed, cast speed, ballista attack speed) is partial while some of those gems are refused.

Every refused skill is refused outside the totem too: curses and other spells without a hit, skills that consume charges or have a cost, a cooldown, a
conversion or a weapon requirement the hit model does not read.

* Modeled: the totem and ballista stats that name no kind of gem, and the deployers' own stats that change the default score.
* `modeled_declared` (not in the coverage number): what needs a declared input. Life, resistances and regeneration of a totem (hits on it),
  Greatwood (totems near), the damage per Rage and per curse, the charge stats of Spell Totem, and the charges,
  the fixed limit and the pause of Ancestral Warrior Totem (charges per second).
* Partial: the stats of the attack, cast and ballista attack speed of a totem's skill; trap stats (Weaver Trap and Poison Trap are refused); hazard
  stats, also for the hazards that are not traps; limit and duration stats of every skill, read for totems and traps only;
  `attack_speed_+%_while_totem_active`, read for the totem's skill only; the banner stats.

Numbers: `docs/evidence/DEPLOYABLES/README.md`.

## Server-side or open

* Splintering Totem: after its number of actions a totem with splinters left places 2 more (a loop of two, 0x1c2e1b0) with one splinter
  less. How long the pieces stand and whether the first one stays was not traced, so a totem with this support is refused.
* `score_gems` has no input for a socketed skill, so it refuses the totems that need one.
* Read by the client and not modelled: the final multipliers of skill speed on the placement of totems and banners (0x2802d80), and the skill speed
  increases that need a state.
* Which targets monsters choose was not searched; the hits on a totem are declared. `trap_repeat_count` has no text, no source and no
  load and is not read.
* Not modeled: Poison Trap (its first stat set deals no hit damage, `display_statset_no_hit_damage`: the gas poisons without a hit; refused);
  hazards that are not traps, also under Izaro's Prototype; Weaver Trap, whose skill is a socketed gem; the stored uses of the grenade in a
  Mortar Cannon as its opening burst; the second skill a Freezing or Null Trap sets off; offerings; the banner made permanent by Enduring Legacy; the areas of totems, traps and banners;
  `trap_skill_added_cooldown_count` as an opening burst; the defences the character gains while it has a totem.
* No totem or trap skill of a player gem reserves Spirit; the banners' reservation effects are `combat.spirit`'s.
* Mines: no player gem (above). Trap throwing speed: the client has two such stats, `flamethrower_tower_trap_throwing_speed_+%` and
  `lightning_tower_trap_throwing_speed_+%`. No code reads them (stat index of #374), and in the dump only `ModType` names them: no mod, passive
  or skill gives them (searched the 202 stat ids with `trap`, and `throwing_speed`). Attack speed applies to the throw.
