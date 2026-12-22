# Character base stats from class and level (#244)

`catalog.class_base/3` gives a naked character's Life, Mana, EnergyShield, Str, Dex, Int, Accuracy,
Evasion, Armour and Spirit from a class and a level, and lets `typed-hit/5` derive an attack's base
accuracy from them. `typed-hit/1` to `/5` results are unchanged when no `character` is given.

## Snapshot

`python -m pob2opt.catalog.class_base --install $game --tools $tools` prints the build and the snapshot digest.
The reader flag `--base` is a superset of `--typed3` (other flags' output is unchanged) and adds the client
`Characters` table. Per class: `id`, `name`, `integer_id`, `base_life` (BaseMaxLife), `base_mana` (BaseMaxMana),
`strength`, `dexterity`, `intelligence` (BaseStrength, BaseDexterity, BaseIntelligence) and the unarmed weapon
`unarmed_min`, `unarmed_max`, `unarmed_speed` (MinDamage, MaxDamage, WeaponSpeed, raw). The snapshot also carries
the constants below, and `load(snapshot, digest)` refuses a stale digest or constants that differ from the code.
A class is addressed by its client `Name`. Duplicate ids or names are refused.

## Constants

`catalog.class_base/3` embeds a `catalog.campaign_rewards/1` snapshot (`campaign_rewards`, with its hash) and a `catalog.client_constants/1` snapshot (`client_constants`, with its hash) and
`load` returns a `ClassIndex` whose `constants` are those client values: `life_per_level` 12, `mana_per_level` 4,
`accuracy_rating_per_level` 6, `base_evasion_rating` 7 (Character.ot) and `max_level` 100 (ExperienceLevels).
See [client-constants.md](client-constants.md). The values below have no client source found yet and stay fixed in
the code with their PoB lines (PoB 2e216b1); `load` refuses a snapshot whose copy differs.

| Key | Value | PoB source |
|---|---|---|
| `life_per_strength` | 2 | CalcPerform.lua 706 |
| `mana_per_intelligence` | 2 | CalcPerform.lua 717 |
| `accuracy_per_dexterity` | 6 | Data.lua 250 `AccuracyPerDexBase`, CalcPerform.lua 712 |

The executable (build 27491293) has the same three factors: functions 0x281da90, 0x281dc00 and 0x281dd10. The stats that move, remove or
double an attribute's own bonus are read by `combat.client_rules` (#388). Iron Grip and Iron Will also remove Strength's bonus (0x281d980).

`strength_per_level`, `dexterity_per_level` and `intelligence_per_level` (Character.ot) are 0 and unread.
Dexterity gives no Evasion and Strength no Armour in this PoB.

Quest rewards come from the client (docs/specs/campaign-rewards.md). `rewards` is "all" (the client preset, the
default), None, or a set of reward ids; their rows add to Life, Mana, Spirit and the attributes like node rows.

## Formulas

Level is an integer in 1..100 (bool refused). `rnd` is PoB's `floor(x + 0.5)` (Common.lua 732). Attributes, Life, Mana and the character accuracy use IEEE doubles in PoB's
order (`base * ((1 + INC / 100) * MORE)`, CalcTools.lua 16-32, 50-57, ModDB.lua 214-252; `(base) * (1 + INC / 100)` for Life and Mana, CalcDefence.lua 74-103; accuracy is `max(0, round(base * (1 + INC / 100) * MORE))` as in the client, 0x270add0, #388),
so values like 25 * 1.82 round to 45 as in PoB, not 46. Integer arithmetic (the base sums, per-level terms) is exact. An explicit `accuracy` keeps the exact integer floor of typed-hit/4.

* Attribute: `max(rnd(base * (100 + INC) / 100 * MORE), 0)` (CalcPerform.lua 435-438), base = class attribute
  plus BASE rows. Class attributes do not scale with level.
* Life: `max(rnd((BaseMaxLife + 12 * level + 2 * Str + BASE rows) * (1 + INC rows / 100)), 1)` (CalcDefence.lua 74-103).
  PoB's own term is `12 * level + 16`: the 16 is the client BaseMaxLife (verified on the real client).
* Mana: `max(rnd((BaseMaxMana + 4 * level + 2 * Int + BASE rows) * (1 + INC rows / 100)), 1)`. PoB `4 * level + 30`: the 30 is BaseMaxMana.
* Spirit: `max(BASE rows, 1)` (PoB keeps Spirit at least 1). EnergyShield and Armour: 0.
  Evasion: 7.
* Accuracy: `6 * (level - 1) + 6 * Dex` (CalcSetup.lua 977, CalcPerform.lua 712). Skill and gear modifiers then
  apply as in the hit: `floor((base + BASE) * (1 + INC / 100))` (CalcOffence.lua 2924).

`attributes`, `accuracy` and `character` take optional `rows`: modifier rows as `modifiers.collect` returns them
(passives and gear). Only `Str`, `Dex`, `Int` rows of kind BASE, INC and MORE count; a conditional row or another
kind is refused. Refused or partial stats that name an attribute are not rows: with a character they are listed in
`Breakdown.base` as `("incomplete", sources)` next to the class, level and base accuracy, and stay in `refused` and `partial`. These rows stay unapplied in `typed-hit/4` and `/5` results.

## Hit model

`HitRequest.accuracy` stays the explicit override. `HitRequest.character = (class name, level)` replaces it for an
attack when `accuracy` is None, under `typed-hit/5` with `DamageReplay(..., class_base=(snapshot, digest))`. The
base is `class_base.accuracy(class, level, rows)` with the worn items' and allocated nodes' attribute rows; the
bucketed accuracy rows then apply as for an explicit accuracy. Refused with a reason: `character` without a class
snapshot or under `/1` to `/4`, `character` together with `accuracy`, a malformed tuple, an unknown class, a level
outside 1..100. `class_base` on an engine below `/5` is refused at construction. Spells never miss, so the class
accuracy is unused for them.

## Audit

`scripts/check_class_base.py --install $game --tools $tools --class-base-hash H --class-stats class_stats.json
[--pob-hits pob_hits.json --cost-hash ... ]` (needs the install; flags as `check_typed_v6.py` plus
`--class-base-hash`). Fails on any mismatch:

1. Every client class has `BaseMaxLife = 16` and `BaseMaxMana = 30` (PoB constant terms) and the IntegerId of
   the PoB class of the same name.
2. Every row of PoB 0.26.0 naked characters (5 levels, all classes) equals `character()` field by field (integers, no tolerance).
3. For the classes in the PoB excerpt (legacy client classes such as Marauder and Templar are listed, not compared), the unarmed weapon equals PoB Data.lua 638-649 (physical 2 to 5, 6 or 8, rate 1.65), reading WeaponSpeed as
   milliseconds (unverified).
4. Per PoB hit scenario (level 50): class accuracy plus the scenario's accuracy rows equals PoB `Accuracy`, and the
   engine's hit chance with `character` equals `AccuracyHitChance`.

Reproduce (class base digest `264c6d97d63a2e66c4d3b7531801dacebead3dd0335b185ac1063d8601a438d2`; the other
hashes as for `check_typed_v6.py`):

```
python scripts/check_class_base.py --install $game --tools $tools --class-stats class_stats.json   --pob-hits pob_hits.json --class-base-hash 264c6d97d63a2e66c4d3b7531801dacebead3dd0335b185ac1063d8601a438d2   --cost-hash ... --timing-hash ... --profile-hash ... --damage-hash ... --passives-hash ... --gear-hash ...   --conversions-hash ...   --allow mace_strike_flat_phys_and_pct,mace_strike_aspd_crit_acc,rolling_slam_ring_added_phys,armour_breaker_amulet_crit,boneshatter_bare,boneshatter_heavy_swing,armour_breaker_enemy_res_armour,rain_of_arrows_ring_amulet
```

`--allow` classes the named scenarios as `allowed:<status>` and exits 0 (as in `check_typed_v4.py`). Expected: every naked
row passes; of 39 scenarios 29 ok, 7 `allowed:unmapped` (the Morning Star weapon has no client mapping),
1 `allowed:refused` (`rain_of_arrows_ring_amulet`), 2 skipped (quality 20). The last line is `records 9a8c6cce4f04fb421275624a2c556163119eafd3ed61d896e2791674393beca6`.

Not run offline: the checks need the client. The unit tests cover the formulas on a synthetic snapshot.
