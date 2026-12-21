# Totems, ballistae and traps (#333)

Opt-in. Rule `deployables/1`. Every number comes from the client. Path of Building (PoB) 0.26.0 is an oracle only. Evidence:
`docs/evidence/DEPLOYABLES/`. Code: `catalog/deployables.py` (reader), `combat/deployables.py` (plan), `evaluation/deployed_score.py`
(`ClientScorer.score_deployed`), `scripts/check_deployables_pob.py` (oracle). Tests: `tests/unit/test_deployables.py`.

## What the client says

* A deployer is an active skill with the type `SummonsTotem` (totems, `TotemsAreBallistae` for ballistae) or `ThrowsTrap`. It deals no
  damage (`base_deal_no_damage`). The skill that does is its child: the effect its gem lists in `GemEffects.AdditionalGrantedEffects`
  (`ShockwaveTotemQuakePlayer`, `SiegeBallistaProjectilePlayer`, `ShrapnelTrapPlayer`, ...).
* Totem: `CastTime` of the deployer (placement), stat set constants `base_totem_duration` (ms), `base_number_of_totems_allowed`.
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

## Model (`combat/deployables.py`)

* Placement or throw time: the deployer's timing row (cast time for a totem, weapon attack time for a trap) at the declared speed
  plus the build's `summon_totem_cast_speed_+%`, with the engine's integer ceilings.
* Totem limit: `base_number_of_totems_allowed` plus `number_of_additional_totems_allowed` (and `additional_ballista_totems_allowed`
  for a ballista); `number_of_totems_allowed_is_1` sets it to 1. Duration: `base_totem_duration` x (1 + `totem_duration_+%`), rounded
  up to a whole 33 ms client tick.
* Trap limit: `TrapBaseLimit` plus `base_number_of_traps_allowed`. Arming time from `GameConstants`, at least
  `hazards_cant_trigger_x_seconds_after_creation` seconds (Controlled Hazard). Throw cooldown and stored uses from the per-level row;
  `placing_traps_cooldown_recovery_+%` scales the cooldown.
* Trap re-triggering, from client stats: the rearm chance (`trap_rearm_surpassing_%_chance`, the worn trap tool's implicit, and
  `hazard_rearm_surpassing_%_chance`, the Rearm support; summed, at most 100), the rearm time
  (`trap_implicit_trap_rearm_time_override_ms`), extra triggers (`trap_repeat_count`) and `traps_can_be_manually_triggered` (no wait
  for an enemy). The trap tool's implicits are fixed rolls read from the weapon base (`DamageReplay.weapon_implicit_stats`); the hit
  model skips them for the child (`Build.neutral_weapon_stats`).
* Damage: the child is scored at the deployer's level by the ordinary hit model with the weapon of the deployer. `totem_damage_+%`,
  `ballista_damage_+%`, `trap_damage_+%`, `hazard_damage_+%` are INC rows, supports' `..._damage_+%_final` are MORE rows, of the kind
  that fits the deployer.
* Totem DPS = one totem's hit x its rate (the child's timing at `totem_skill_attack_speed_+%` and the like) x totems kept up.
  Trap DPS = hit x triggers per second.

## Declared inputs (model choices for #135)

* Totems kept up: `min(limit or declared count, duration / placement time)`. A new totem is placed as soon as the placement time
  allows. The client states no other rule.
* Trap triggers: only the wait for an enemy to arrive (`wait_us`, default 0) is declared. One trap goes off (1 + repeats) / (1 - p)
  times on average (p the rearm chance; without end at p = 100%). A trap lives from its throw to its last trigger (arming plus the
  wait, then rearm time plus the wait per further trigger), so at most limit x triggers / lifetime triggers go off per second, and no
  more than the throw rate (one throw per the longer of the throw time and the cooldown) times the triggers per trap. Stored uses
  are an opening burst and are not scored. A trap that always rearms with no rearm time and no wait is refused.
* Speeds are whole percents; the Spell Totem MORE speed is rounded down to a whole percent.
* Payment is not scored (unlimited mana), as in `client-score.md`.

## Oracle

`scripts/check_deployables_pob.py` runs PoB 0.26.0 headless (`Pob2Engine` on `runs/p12-dev`) for nine deployers at levels 1, 10 and
20 and mod and support variants: 120 scenarios, 444 compared fields, 0 mismatches. Compared: the child's average damage, speed and
DPS, totem limit and duration, trap throw cooldown, the effect of placement speed as a ratio to the base variant. Damage is compared
within half a point (PoB rounds each end of a damage range to a whole number; `typed-hit-4.md`).

Not compared, with the reason:

* Placement time and trap limit: PoB uses one base placement time (0.6 s) for every totem and reads a trap limit of 0; the client
  gives a cast time per skill and `TrapBaseLimit`. The client value is used.
* Trap Damage on the deployed trap: PoB does not apply it to the child. No oracle row; the engine applies it.
* Shrapnel Trap damage: PoB gives 6.6 at every level where its own data scales the multiplier; cause unverified, no oracle row.
* Flame Effigy: no PoB skill with this id. Not claimed.

## Coverage map

`scripts/coverage_map.py` claims, for the nine compared deployers and their hit children, the deployer stats a scorer path consumes as
numbers (`base_totem_duration`, `base_number_of_totems_allowed`) plus the four mod stats and the one support stat of the oracle rows.
Overall 18.86% to 19.12% (+76 units; skills 9.81% to 9.95%, supports 9.63% to 9.82%, mods 25.97% to 26.13%, passives 17.14% to
17.78%). The kind flags (`is_hazard`, `skill_used_by_totem`, ...) only recognise a skill and stay unclaimed, so a deployer is partial
at best. Unclaimed: the other deployers (meta
totems, Ancestral Warrior, Concussive, Poison, Null and Weaver traps, Flame Effigy), totem life and resistances, supports other than
placement speed, movement while performing the action.
