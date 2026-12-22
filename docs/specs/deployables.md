# Totems, ballistae, traps and banners (#333)

Opt-in. Rules `deployables/3` and `banners/2`. Every number comes from the client. Path of Building (PoB) 0.26.0 is an oracle only. Evidence:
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
* lets the timed replay bind a child although its types say it is triggered (`Triggered`, `InbuiltTrigger`, `TriggersOtherSkill`,
  `TotemCastsAlone`).

Two small hooks: `HitRequest.extra_rows` (modifier rows judged with the character's) and `Build.speed_pct`, default unchanged.

## Rules in the client executable

Static analysis of build 27491293, RVAs, no code kept. The functions that read each stat named here: `docs/evidence/DEPLOYABLES/exe-stat-reads.json`
(from the stat index of #374). "No reference found" there means that no code names the stat: such a stat follows its client text.

| Rule | Where |
|---|---|
| Trap throw recovery = 100 + `base_cooldown_speed_+%` + `placing_traps_cooldown_recovery_+%` (only when the skill throws traps), all summed | 0x2793f50, 0x2794337 |
| Rearm: the trap stores R = `hazard_rearm_surpassing_%_chance` + `trap_rearm_surpassing_%_chance` when it is made. After each trigger it rearms always when R > 99, else on a roll below R; when it rearms, R drops by 100 | 0x1ed1e1a, 0x1ed1150, 0x1ed121e |
| Rearm time: `trap_implicit_trap_rearm_time_override_ms` when the trap has it (Lead and Heavy Trap, 4000 ms). Else the length of the trap model's animation `detonate_nondestructive_01`; 1.25 s (constant at 0x3bd5d14) only for a model without one | 0x1ed11f0, 0x1ed16fb |
| After the rearm time the trap arms again: arming time and hold as after the throw | 0x1ed1760, 0x1ed19e0 |
| Arming time = `TrapBaseArmingTimeMs` x (100 + `trap_arming_duration_+%` + the detonation time increases) / 100, rounded half away from zero, plus `hazards_cant_trigger_x_seconds_after_creation` seconds; at least one tick (1/30 s) | 0x282e8c0, 0x28221e0, 0x1ed1980 |
| A trap goes off at least 1 tick after it is set off, and 6 ticks (0.2 s, constant at 0x3bd56b0) after the player's previous one | 0x1ed2320 |
| A trap that will not rearm leaves the limit when it is set off. One that rearms keeps its place. A trap thrown at the limit removes the oldest, which does not go off | 0x1ed2140, 0x1c14e90, 0x2225b10, 0x1ee0c50 |
| Limit of a trap or totem skill = base + the stats of its kind + `base_limit_+` + the `..._skill_limit_+` of its types, x 2 with `skill_has_double_limit`; totems x 2 again with `keystone_ancestral_bond` | 0x276c580, 0x276be50, 0x276c360, 0x275d7c0 |
| Totem duration = (base + added ms) x (100 + V + `totem_duration_+%`) / 100 x F, rounded half away from zero. V: the sum of the skill effect duration increases, at least -99. F: the product of the final multipliers | 0x276b430; V 0x27313e0, F 0x2732510, added 0x2732b30 |
| Ballistae placed at once: with `when_placing_a_ballista_totem_place_totems_equal_to_your_max_totem_count` all of the limit | 0x27c6750 |
| Speed of a totem's skill: `totem_skill_attack_speed_+%` and `ballista_attack_speed_+%` join the attack speed sum, `totem_skill_cast_speed_+%` the cast speed sum | 0x270bb70, 0x2712150 |
| `ascendency_tactician_totem_skill_speed_+%_final` multiplies the speed of a skill used by a totem | 0x2802d80 |
| Totem level: the gem level through `MinionGemLevelScaling` | 0x276bc30 |
| Totem life = `DefaultMonsterStats.AllyLife` at that level x `LifeMultiplier` / 100, cut to a whole number, x (100 + `totem_life_+%`) / 100 x (100 + the support's final) / 100, rounded half away from zero | 0x276e0b0 |
| Glory generation = `glory_generation_+%` + `glory_generation_+%_for_banners` (banner skills); Glory per hit and `banners_gain_X_glory_per_second` are scaled by it and held in hundredths | 0x2823a60, 0x2824a60, 0x2825220 |
| Glory cost = the skill's cost x (100 + `difficulty_of_meeting_conditional_requirement_+%`) / 100 x (100 + `support_glory_required_+%_final`) / 100, cut to a whole number | 0x27c0b70 |
| Speed a totem gains with age: percent per second x the age in seconds, cut to a whole number, at most the cap | 0x1d86a00 |
| `banner_duration_+%` joins the skill effect duration sum | 0x27313e0 |

## Model of a deployed skill (`combat/deployables.py`)

* Level: `totem_skill_gem_level_+` or `trap_skill_gem_level_+` and `hazard_skill_gem_level_+` raise the deployer and its child.
* Placement or throw time: the deployer's timing row (cast time for a totem, weapon attack time for a trap) at the declared speed, for a
  totem plus `summon_totem_cast_speed_+%`, with the engine's integer ceilings. A trap throw is an attack and does not take that stat.
* Totem limit: the base is `base_number_of_totems_allowed`. The kind's stats are `number_of_additional_totems_allowed`,
  `additional_ballista_totems_allowed` (ballistae), `additional_melee_attacking_totems_allowed` (Shockwave Totem) and
  `additional_attacking_totems_allowed` (both); `number_of_totems_allowed_is_1` sets the limit to 1. A trap's base is `TrapBaseLimit`, its
  stats `base_number_of_traps_allowed` and `number_of_additional_traps_allowed`.
* Duration: the stat lists and the arithmetic are those of `combat.curses` (#368), shared through `combat/effect_duration.py`; the result is
  rounded up to a whole 33 ms client tick. The plan lists every duration row it does not read in `unapplied`, with the reason: the terms
  per Strength, Intelligence, Tribute, charge or Frozen enemy without their count in `Scenario.counts`, and those that need a state
  (`effect_duration.NOT_READ`). `totem_duration_+%_final_from_spell_totem` belongs to Spell Totem, which is refused. A support that admits
  only the deployed skill does not change its deployer's limit or duration.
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

## Declared inputs and model choices (#135)

Of a deployed skill (`deployables.Scenario`):

* `totems`: totems placed, default the limit. Kept up: `min(limit or declared, lifetime x totems per placement / placement time)`; a new
  totem is placed as soon as the placement time allows.
* `wait_us`: the wait for an enemy, default 0; none for `traps_can_be_manually_triggered`.
* `hits_per_second`: how often the enemy's hit lands on one totem, default 0. The totem then loses the expected hit, lowered by its
  resistance (75% at most plus `totem_maximum_all_elemental_resistances_%`) and physical reduction, less its regeneration, and is
  replaced when it dies.
* `totems_near`: allied totems near one supported by Greatwood, default 0.
* `counts`: the attributes, Tribute and charges the duration terms per a count need, default none.
* Stored uses are an opening burst: reported, not scored. Payment is not scored (unlimited mana), as in `client-score.md`.

## Banners (`combat/banners.py`)

War, Defiance and Dread Banner cost 100 Glory, stand 10 s and earn Glory from attack hits, 100% of the monster's Power
(`active_skill_generates_mp_%_glory_per_attack_hit`), 50% less from Unique monsters, also while a banner stands. The Glory popup: a
skill gains Glory from one monster at most once per 0.5 s; Power is 1, 2, 5 and 20 for Normal, Magic, Rare and Unique. The Banner popup:
one banner stands at a time.

`score_banner` scores the build with the banner's buff held and without it and weights them over the placement cycle:

* the buff rows and their magnitude are the ones of `skill-buffs.md` (`combat.buffs`, `banner_aura_effect_+%` included);
* Glory per second = enemies hit (`banners.Scenario.enemies`, default 1) x Glory per hit / mean time between hits that count, plus
  `banners_gain_X_glory_per_second`. After a hit that counts, the next is the first use at least 0.5 s later that lands (engine choice:
  uses are evenly spaced);
* the next banner is placed when the last one has ended and its Glory is there. Placing it earlier would spend standing time, so more Glory
  never lowers the score. Placing takes the banner's cast time, in which the build does not attack (engine choice). When the Glory comes
  late, the gap is the missing Glory over the Glory per second without the banner;
* the banner is placed only when the cycle gives more dps than never placing it; the report says `placed` and why not. Defiance and Dread
  Banner change no dps, so by default they are not placed. `banners.Scenario.every_s` declares that the character places one every so many
  seconds, whatever it costs; faster than the Glory and the duration allow is refused;
* the duration follows the general rule above with `banner_duration_+%` in its sum; rows not read are in the report's `unread`;
* `on_banner_expiry_recover_%_of_required_glory` gives that share back when the banner expires. No code of the client loads this stat
  or `glory_generated_from_unique_monsters_+%_final`: both follow their client text;
* `support_glory_required_+%_final` and `difficulty_of_meeting_conditional_requirement_+%` change the cost.

Placement speed is not read: the client also applies the skill speed increases and final multipliers of a banner (0x2803c80).
The Glory lost after 15 s without a gain is not reached while attacking and is not scored.

## Oracle

`scripts/check_deployables_pob.py` runs PoB 0.26.0 headless (`Pob2Engine` on `runs/p12-dev`) as a check: 12 deployers at levels 1, 10 and 20 with mod and
support variants, 225 scenarios. 123 have an oracle row: 684 compared fields, 0 differences. Compared: the child's average damage, speed
and DPS, totem limit, life and duration, trap throw cooldown, +1 to the level of trap skills, and the effect of placement speed as a ratio
to the base variant. Damage is compared within half a point (PoB rounds each end of a damage range to a whole number; `typed-hit-4.md`).

Not compared, with the reason:

* Placement time and trap limit: PoB uses one base placement time (0.6 s) for every totem and reads a trap limit of 0; the client
  gives a cast time per skill and `TrapBaseLimit`. The client value is used.
* Trap Damage on the deployed trap: PoB does not apply it to the child. No oracle row; the engine applies it.
* Shrapnel Trap damage: PoB gives 6.6 at every level where its own data scales the multiplier; cause unverified, no oracle row.
* Flame Effigy: no PoB skill with this id.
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

`combat.deployables.claims` and `combat.banners.claims`. Modeled: `base_number_of_totems_allowed` and `base_totem_duration` of the deployers
scored. Every other stat is partial, with what is missing as its reason:

* totem stats: the totems with a socketed skill are refused (Spell Totem, Mortar Cannon, Ancestral Warrior Totem), and so is Izaro's
  Prototype, whose pulse has no hit of its own. The bow totem (`SummonMetaTotemBallistaPlayer`) is refused too, but its gem is marked unused
  in the client;
* ballista stats: Mortar Cannon is refused;
* trap stats: Weaver Trap (a socketed skill) and Poison Trap (no hit damage) are refused;
* hazard stats: also the hazards that are not traps;
* limit and duration stats of every skill: read for totems and traps only;
* stats that change the score only with a declared input (hits on a totem, a wait, totems near).

65 units that counted as modeled before are partial for the first of these reasons: `totem_damage_+%` 29, `summon_totem_cast_speed_+%` 27,
`number_of_additional_totems_allowed` 6, `totem_duration_+%` 3. They return when those totems are scored.
Numbers: `docs/evidence/DEPLOYABLES/README.md`.

## Server-side or open

* Splintering Totem: after its number of actions a totem with splinters left places 2 more (a loop of two, 0x1c2e1b0) with one splinter
  less. How long the pieces stand and whether the first one stays was not traced, so a totem with this support is refused.
* Read by the client and not modelled: more totem damage per Rage, per curse on the character, per Devotion and while no totem was summoned
  recently (0x26ae760); the skill speed terms of the placement of totems and banners (0x2803ae0, 0x2803c80).
* Which targets monsters choose was not searched; the hits on a totem are declared. `trap_repeat_count` has no text, no source and no
  load and is not read.
* Not modeled: Poison Trap (its first stat set deals no hit damage, `display_statset_no_hit_damage`: the gas poisons without a hit; refused);
  hazards that are not traps; the meta totems (Spell Totem, Mortar Cannon, Ancestral Warrior, the unused bow totem) and Weaver Trap,
  whose skill is a socketed gem (Spell Totem and Ancestral Warrior also use charges); Izaro's Prototype (no direct hit); the second skill a
  Freezing or Null Trap sets off; offerings; the banner made permanent by Enduring Legacy; the areas of totems, traps and banners;
  `trap_skill_added_cooldown_count` as an opening burst; the defences the character gains while it has a totem.
* No totem or trap skill of a player gem reserves Spirit; the banners' reservation effects are `combat.spirit`'s.
* Mines: no player gem (above). Trap throwing speed: the client has two such stats, `flamethrower_tower_trap_throwing_speed_+%` and
  `lightning_tower_trap_throwing_speed_+%`. No code reads them (stat index of #374), and in the dump only `ModType` names them: no mod, passive
  or skill gives them (searched the 202 stat ids with `trap`, and `throwing_speed`). Attack speed applies to the throw.
