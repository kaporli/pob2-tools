# Character modifiers in the hit (#239)

> Retired (#259, PR 2): `catalog.gear_mods/1` and the hand stat table it read are gone from the engine, so the `typed-hit/4` rule and its audit
> (`python scripts/check_typed_v4.py`, records digest `664076ca...`, lexicon group `6b58dd84...`) no longer exist. `check_typed_v4.py` is now a
> library of the scenario recomputation and the PoB comparison that `check_typed_v6.py` and the oracle checks import. The text below is the
> record of the rule as it was.

Rule `typed-hit/4` adds allocated passives, worn gear and supports to the connected typed
hit. It applies when the damage snapshot is `catalog.typed_damage/3` and `DamageReplay` got
`passives=(snapshot, digest)` (`catalog.passives/2`, #237, #259; a third element pins the stat set) or `gear=(snapshot, digest)`
(`catalog.gear_mods/1`, #238); each is validated with its `load()`. A snapshot that is not
supplied contributes no modifiers (its nodes or mods are then unknown and refused). With an older damage snapshot the rule stays `typed-hit/1` or `/2` and
`HitRequest.nodes` or `items` are refused ("nodes and items require typed-hit/4").

`DamageReplay` also needs `conversions=(snapshot, digest)` (`catalog.skill_conversions/1`,
`python -m pob2opt.catalog.skill_conversions --install $game --tools $tools`) when the rule
applies. Skill damage conversion and gain-as are not modeled in any rule, so `typed-hit/4`
refuses every level or part whose stat set (primary or part, constant, implicit or per-level, nonzero)
holds a stat id containing `convert` or `gain_as`/`gained_as`: "skill damage conversion
unmodeled". Parts also inherit the primary set's hits. The command prints the number of refused
level/parts and the stat ids. `typed-hit/1` to `/3` are unchanged.

Under a `typed-hit/4` replay, a conversion skill is refused even with no nodes and no items,
where `typed-hit/3` returned a value. This is intentional: conversion is modeled by [typed-hit/5](typed-hit-5.md), selected by a
`catalog.skill_conversions/2` snapshot.

With no nodes and no items, apart from that refusal, the result equals `typed-hit/3` for every request (same hits,
`Breakdown`, encounter result). `typed-hit/1`, `/2`, `/3` are unchanged.

## Inputs

`HitRequest.nodes`: tuple of allocated graph ids. `HitRequest.items`: tuple of worn items as
`gear.item_modifiers` takes them (`{slot, base_id, mods: [{mod_id, values}]}`). Bad input
(unknown node, repeated id, bool, unknown mod or slot, value outside the client range, a local
stat on a non-weapon) refuses the request. `HitRequest.accuracy` stays the explicit base.

A worn weapon (slot `Weapon 1` or `Weapon 2`, base listed in the damage snapshot) is the hit's
weapon. A `weapon_id` that differs is refused; two worn weapons are refused. Without a worn
weapon, `weapon_id` is used as before.

## Pipeline, per damage type

1. Weapon base and implicit conversion or added damage (`weapon_ranges`).
2. Local block, attacks only (PoB `Item.lua` `BuildModListForSlotNum`):
   * per type `base + local added` (2515-2516); physical x `(1 + local physical inc / 100)`,
     rounded half up (2523); a type is kept only when both ends are positive (2530).
     Quality is not modeled.
   * Conversion answer: `base.weapon.PhysicalMin` read at 2515 is the base after an implicit
     conversion, so the remaining physical takes the local physical increase and the
     converted element does not (it would take `LocalFireDamage` and `LocalElementalDamage`
     at 2525-2527, neither is modeled). `bases.lua` was not read; the post-conversion base
     is taken from `catalog/implicits.py`, which mirrors it.
   * attack time: `rate = round(round(1000 / time_ms, 2) * (1 + inc / 100), 2)` (2506,
     `bases.lua` 320), time = 1e6 / rate rounded to whole microseconds. A zero local speed
     increase keeps the exact base time.
   * crit: `round((base + crit_bp / 100) * (1 + inc / 100), 2)` percent (2540).
   * local accuracy becomes a BASE `Accuracy` row for this weapon's attacks (2545-2553). Its
     source is the `+`-joined sources of the block, since the block sums its mods.
   * a spell hit ignores the block; its sources are listed as unapplied.
3. Global flat added damage: BASE rows `<Type>Min` and `<Type>Max` join the base before the
   skill multiplier, as PoB does (`CalcOffence.lua` 4351-4356: `(source + added) * baseMultiplier`).
   The client tables model no such row today, so only synthetic rows exercise it.
4. Skill multiplier.
5. INC: every INC row summed once per type with the supports' INC. PoB name lists
   (`CalcOffence.lua` 57-70, used by `calcDamage` 193-232, call at 4422):
   physical: `Damage`, `PhysicalDamage`; fire: `Damage`, `FireDamage`, `ElementalDamage`;
   cold: `Damage`, `ColdDamage`, `ElementalDamage`; lightning: `Damage`, `LightningDamage`,
   `ElementalDamage`; chaos: `Damage`, `ChaosDamage`.
6. MORE: each support MORE row, then each character MORE row, separately.
7. Crit chance: `round((base + sum BASE) * (1 + sum INC / 100), 2)`, capped at 100 and floored
   at 0 (4083). Base is the weapon crit after step 2 for attacks, unless the skill has its own
   crit, which replaces the weapon and its local block (2739, 2763); the skill crit for
   spells. A `cannot_crit` support forces 0. Crit multiplier (4187-4196):
   `extra = (100 + sum BASE) / 100 * (1 + sum INC / 100) * product MORE`, rounded to 2 places and
   floored at 0, multiplier `1 + extra` (4223, 4232; no enemy crit modifiers are modeled). The catalog rows
   (`base_critical_strike_multiplier_+` and the attack and spell variants) are INC rows
   as PoB parses them, so with the player base of 100 they scale it.
8. Accuracy (2924): `floor((base + sum BASE) * (1 + sum INC / 100))`, then hit chance as in
   `typed-hit/3`. Distance penalty and hit chance modifiers are not modeled. Spells ignore it.
9. Speed (3177-3182): `speed = 1 / (time / round(1 + inc / 100, 2))`. The sum of matching
   Speed INC rows is folded into `speed_pct` as `speed_pct * (100 + inc) / 100`, which must
   be a positive whole percent or the request is refused. Attack speed rows (tag `Attack`)
   apply to attacks, cast speed rows (tag `Cast`) to spells, skill speed (no tag) to both.
10. Mitigation and hit-chance weighting are as in `typed-hit/3`.

Arithmetic is exact (`int` and `Fraction`). Damage is not rounded to integers per end as PoB
does at 4422; the audit tolerance covers it.

## Weapon-slot conditions

`Item.lua` 2543-2552 gives these mods on a weapon a `MainHandAttack` or `OffHandAttack` condition
(no flags, keyword none or Attack): `Accuracy`, `CritMultiplier`, `ImpaleChance` (not Spell),
`LifeOnHit` and `ManaOnHit` (Attack), `PhysicalDamageLifeLeech` and `PhysicalDamageManaLeech`
(Attack); `PoisonChance` and `BleedChance` (not Spell) get the condition added. Only `Accuracy` and
`CritMultiplier` are modeled rows: from a worn weapon slot they apply to attacks only and are
"unapplied: weapon condition" on a spell. The same mods on other slots stay ordinary globals.
The weapon type filter (both ends positive, 2530) runs for every attack under `typed-hit/4`, with or
without a local block.

## Row scope

A row applies when its `tags_required` and `keywords_required` are both satisfied by the
active skill's types (the split exists for damage over time later). From the types, as PoB
builds them (`CalcActiveSkill.lua` 566-648): tags `Hit` if Hit; `Attack` for an attack,
else `Cast` and, with the Spell type, `Spell`; `Melee`, else `Projectile`; `Area`. Keywords
`Hit`, `Attack`, `Spell` when the skill has that type. Every required item must be present.

## Trace

`Breakdown` keeps `modifiers` (supports) and adds, all empty without nodes and items:

* `applied`: `(source, name, kind, value)` for each applied row. Sources are `passive:<id>`
  and `item:<slot>:<mod_id>`.
* `unapplied`: `(source, name, kind, value, reason)` for modeled rows that do not change the
  hit: attributes ("attribute: no effect on the hit"), scope misses ("scope: needs Spell"),
  accuracy on a spell, names the hit does not use, and a local block on a spell.
* `refused`: `(source, stat, reason)` for stats the catalogs refuse, including whole
  mods refused as "partly modeled damage mod" (stats joined by a comma).
* `partial`: `(source, refused stats)` for mods applied with a non-damage stat refused.
* `local`: the applied weapon block as `(name, value)` pairs: slot, sources, ranges after the
  block, `attack_time_us`, `crit_pct`.

A row kind the model cannot place (BASE damage, MORE accuracy, MORE crit chance, a flat range
that would go negative) refuses the request.

## Differences to know

* Crit multiplier INC rows are applied as INC, not as BASE, following the catalog.
* `scale()` in `catalog/hit_supports.py` takes typed `increased` entries `(value, types)` and
  `more` entries; calls with int `increased` behave as before.

## Audit

```powershell
python scripts/check_typed_v4.py --install $game --tools $tools --cost-hash $c --timing-hash $t --profile-hash $p --damage-hash $d --passives-hash $pa --gear-hash $g --conversions-hash $cv --constants-hash $k [--pob-hits pob_hits.json] [--targets targets.json]
python -m pytest -q tests/unit/test_typed_hit4.py tests/unit/test_check_typed_v4.py
```

1. Regression: every modeled level and part with no nodes and items equals `typed-hit/3`, except
   conversion refusals (counted as `conversion_refused`).
2. Scenarios (pinned to the old hand-table stat list: `PINNED`, read through a pinned passives index; the recomputation covers only that set; since #259 passive rows come from the client lexicon, see passives.md) from the real snapshots on one attack and one spell: one per modeled stat (lowest
   node id, first item mod at its top roll) plus a combined one, recomputed from stat ids with
   separate tables and exact arithmetic. Hit chance, base crit, crit multiplier, per-type
   before and after, scaled ranges must be equal, and every unmodeled node stat must be in
   `refused`.
2b. Lexicon scenarios: one per tree stat the lexicon reads and `PINNED` lacks (attack and spell), on the full lexicon. The hit equals the recomputation over the pinned stats of the node and every row and refusal is applied, unapplied (with the reason) or refused. Second output line, own records digest.
3. `--pob-hits`: JSON list of PoB scenarios (format in the script docstring). Hit chance and
   base crit exact, effective crit within 1e-9, damage per type (non-crit, before
   mitigation) each end within 1/2.

PoB attack time (`CalcOffence.lua` 3070-3182): `rate = round(base rate * (1 + local inc / 100), 2) *
(1 + attackSpeedMultiplier / 100)`; `time = 1 / rate + additionalAttackTime / (1 + attackSpeedMultiplier / 100)`;
`speed = 1 / (time / round((1 + inc / 100) * more, 2))`. The engine's timed replay (#221) computes
`(weapon time + offset) / ((100 + attack_speed_multiplier_raw) / 100 * speed_pct / 100)` from client
rows, the same formula; differences in the audit come from the skill rows (offset and multiplier), shown
as evidence on a mismatch.

Speed folding is covered by the unit tests, not the audit. The real-data audit has not been
run (no game install in this worktree); it is exercised on a synthetic world in
`tests/unit/test_check_typed_v4.py`.

## PoB end-to-end comparison (Steam 27491293, historical)

Historical: the PoB 0.26.0 dataset in `docs/evidence/P07/pob-scenarios-2e216b1/` supersedes the 0.23.1 table below. Under typed-hit/4 it gives 21 of 39 exact; see that directory's README for the audit commands.

The former `runs/hit-excerpt/pob_hits.json` (not committed): 39 scenarios computed by the local PoB 0.23.1 engine
(class, level, skill, allocated nodes, crafted items, supports, enemy). Results:
11 exact matches, 2 skipped (item quality 20, unmodeled), 4 refused, 22 allowed with
verified causes. Hit chance is not independent here: base accuracy is back-solved from
PoB's final accuracy.

| Cause | Scenarios | Evidence |
|---|---|---|
| PoB 0.23.1 skill data older than the client | fireball_bare, fireball_fire_nodes, fireball_spell_dmg_weapon, spark_bare, spark_lightning_nodes, spark_boss_default, arc_cold_fire_mix, armour_breaker_flat_fire_nodes, boneshatter_phys_aspd | PoB 2e216b1 `act_*.lua` level 1 equals the engine: Fireball fire 9 to 13 (0.23.1: 8 to 12), Spark lightning 1 to 10, Armour Breaker `additionalAttackTime` 0.15 and Boneshatter 0.45 (0.23.1 uses attack speed multipliers -20% and -40%). |
| PoB 0.23.1 weapon base older than the client | mace_strike_flat_phys_and_pct, mace_strike_aspd_crit_acc, rolling_slam_ring_added_phys, armour_breaker_amulet_crit, boneshatter_bare, boneshatter_heavy_swing, armour_breaker_enemy_res_armour | Morning Star 33 to 49 at 1.45 in 0.23.1; no client base reproduces it (PoB 2e216b1 `mace.lua`: 34 to 51, rate 1.35, Sunder implicit). |
| Gear refuses "adds X to Y damage to spells" mods (#238) | fireball_controlled_destruction, fireball_witch_ring_amulet, spark_added_lightning_amulet, frostbolt_cold_flat_res_pen, freezing_shards_controlled_destruction | The engine lists the refused mod on the Breakdown. |
| Passive stat refused (`bow_attack_speed_+%`) | bow_shot_aspd_crit | Listed as refused on the Breakdown. |
| Refused by design | ice_shot_elemental_nodes, lightning_arrow_phys_lightning, lightning_arrow_conc_area (skill conversion, #242), rain_of_arrows_ring_amulet (manual gem gate, #221) | |

A rerun of these scenarios on a PoB build matching the client would remove the drift rows.

Reviewed inputs: typed/3 `6a14155b...`, passives `a2767393...` (since #259 `ae8a3f68...`, schema `/2`), gear `e7b55cc8...`, skill
conversions `612515dd2d6226cfcc9ec61e160d9b921f1d11a5c6f073ebfe7392c2d5170d81` (7002 level and
part rows refused). Audit records digest
`664076cae151f765262f75be76e490f16e855a5fb2c9fd19deff9045863a60d8`: 6725 parts identical to
typed-hit/3, 143 node and item scenarios recomputed independently.
