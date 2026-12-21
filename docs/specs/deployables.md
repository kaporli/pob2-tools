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
* Mines: the client has no player mine skill in build 27491293. Search (recorded in the snapshot, `mines`): no `ActiveSkillType`
  with "mine" in its id, no `GameConstants` row, no `...Player` effect id with "mine", no `ActiveSkills.SkillMine` entry other than
  the default row. Grenades (`DetonatesAfterTime`) and `Detonator` skills are not mines and are not modeled here.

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
* Trap limit: `TrapBaseLimit` plus `base_number_of_traps_allowed`. Arming time and expiry from `GameConstants`. Throw cooldown and
  stored uses from the per-level row; `placing_traps_cooldown_recovery_+%` scales the cooldown.
* Damage: the child is scored at the deployer's level by the ordinary hit model with the weapon of the deployer. `totem_damage_+%`,
  `ballista_damage_+%`, `trap_damage_+%`, `hazard_damage_+%` are INC rows, supports' `..._damage_+%_final` are MORE rows, of the kind
  that fits the deployer.
* Totem DPS = one totem's hit x its rate (the child's timing at `totem_skill_attack_speed_+%` and the like) x totems kept up.
  Trap DPS = hit x triggers per second.

## Declared inputs (model choices for #135)

* Totems kept up: `min(limit or declared count, duration / placement time)`. A new totem is placed as soon as the placement time
  allows. The client states no other rule.
* Trap triggers: a trap is alive from its throw until it goes off (arming time plus the declared `wait_us`, default 0), so at most
  limit / lifetime traps go off per second, capped by the throw rate (one throw per the longer of the throw time and the cooldown).
  `triggers` (default 1) is how often one trap goes off. Stored uses are an opening burst and are not scored.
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

`scripts/coverage_map.py` claims, for the nine compared deployers and their children, the deployer stats the model reads and the
kind flags, plus the four mod stats and the one support stat of the oracle rows. Overall 18.86% to 19.18% (+93 units; skills
9.81% to 10.18%, supports 9.63% to 9.82%, mods 23.80% to 23.95%, passives 14.96% to 15.61%). Unclaimed: the other deployers (meta
totems, Ancestral Warrior, Concussive, Poison, Null and Weaver traps, Flame Effigy), totem life and resistances, supports other than
placement speed, movement while performing the action.
