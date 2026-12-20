# Weapon-class rows and gear rows from the client lexicon

Rule `typed-hit/6` is [typed-hit/5](typed-hit-5.md) plus three changes. `typed-hit/1` to `/3` are unchanged: their results
and digests are pinned. `typed-hit/4` and its audit are retired, and so is the `typed-hit/5` audit (#259, PR 2): both needed `gear_mods/1`.

## Selection

A `catalog.gear_mods/2` snapshot selects the rule: `DamageReplay(gear=(snapshot, hash[, only]))` with a `skill_conversions/2`
snapshot gives `typed-hit/6`; with a `/1` conversions snapshot it refuses. A `gear_mods/1` snapshot is refused (`gear.load`: retired). With no gear snapshot
the run is `typed-hit/5`. No flag.
`python -m pob2opt.catalog.gear --install $game --tools $tools` captures it: the mods plus `stat_text` (the `Stats` row and the
description entry of every stat on an item mod), as `catalog.passives/2` does.

## Weapon-class rows

A row with a `weapon_class` (the lexicon's `Bow`, `Dagger`, `Weapon1H`, `WeaponMelee`, ...) applies to an attack when the
equipped weapon has every class it names, and never to a spell. PoB: `getWeaponFlags` (`CalcActiveSkill.lua` 336-372) builds
`ModFlag[info.flag]`, `Weapon1H` or `Weapon2H` and `WeaponMelee` or `WeaponRanged` from `data.weaponTypeInfo` (`Data.lua`
616-637); `weapon1Flags` starts at 0 (527) and is only set for an attack (557-561), so a spell's `skillCfg.flags` (718) carries
none. A mod is found when all its flag bits are in the config flags. The client class gives the flag
(`modifiers.WEAPON_CLASS_FLAGS`; the client's `Warstaff` bases are PoB's type `Staff`), one or two hands comes from the client
(`two_slots` of the skill requirement's wieldable classes). Rows that do not match stay unapplied with
`weapon class: needs <flags>, worn <flags>` (a spell: `a spell hit has no weapon flags`). `modifiers.bucket(weapon_flags=None)`
keeps the `/4` and `/5` reason `weapon class: needs <flags>`.

## Gear rows

Global gear rows come from the lexicon (`client_stats.rows`) instead of the hand table, whatever the scope. The local weapon
block (`_LOCAL`) and the local armour stats (`_LOCAL_ARMOUR`) keep their handling and are read first. A mod is no longer refused
whole when one of its stats is refused: it gives the stats the lexicon reads and lists the others (`partial`, `refusals`), as a
passive node does (the hand table refuses a mod with a refused damage stat). `gear.load(..., only=...)` pins the stat set for audits.
The hand table is gone from the engine; `scripts/pob_stat_table.py` keeps it as the test reference: of its 97 stats, 58 are on item mods; the lexicon gives the hand rows for 57 and
differs on `sword_attack_speed_+%` by PoB's `Hit` tag only (`tests/unit/test_typed_hit6.py`).

## Rows without a consumer

Under `/6` the flat added names (`<Type>Min`, `<Type>Max`) are consumed even though the lexicon lists them `no consumer for ...`: they join the base before the
skill multiplier, scoped by the row's own tags (`modifiers._flat_consumed`, gated on the rule). `/4` and `/5` still list them unapplied.

A named row whose name the hit does not read (`ElementalMin`, `ElementalMax`, `ElementalDamageGainAsChaos`, ...) is listed as
unapplied (`no consumer for <name>` from the lexicon, or `modifier name not used by the hit`). It does not raise, on an attack
or a spell. A sweep of every row of every passive and item stat of the client at all weapon flags raised nothing.

## Audit

`scripts/check_typed_v6.py` (commands and expected results in `docs/evidence/P07/pob-scenarios-2e216b1/README.md` and
`docs/evidence/P07/lexicon-2e216b1/README.md`):

1. The `/4` scenario set and the 2079 conversion rows run on a `/6` engine whose passives and gear are pinned to the old stat
   list. The first line is the `/5` digest, so `/6` changes none of those results. `expect()` stays restricted to that set.
2. Weapon-class scenarios: each weapon-class stat on a passive node (a one-stat copy of the real node) or a single-stat
   gear mod, on every client weapon class with a modeled attack and on a spell. The expectation is the same scenario with the
   class-free twin stat when an independent flag table says the weapon has the flags, and with no stat otherwise. The table's
   hands are checked against the client's `two_slots`. Own digest.
3. Gear lexicon against the hand table (the 58).
4. `--pob-hits`, `--targets`, `--detail`: the PoB sets under `/6` with the full lexicon, and each target stat's apply status.

## Partial gear mods

A mod with a read stat and an unread one gives the read rows and appears in `Breakdown.partial` as `(source, unread stats)`; each unread stat is in
`Breakdown.refused` with its reason (`tests/unit/test_typed_hit6.py`). A mod with no read stat is only in `refused`.

## Results (Steam 27491293, PoB 0.26.0 at 2e216b1)

Gear snapshot `catalog.gear_mods/2` hash `188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8` (3085 stats with text; `/1` is
was `e7b55cc8...`, retired). Pinned records digest `a12ee642...` (equal to typed-hit/5), weapon-class scenarios 348 (29 stats, 11 classes, 73 applied, 275
unapplied) digest `723790eda91b3da555aa22414e9ea5ae3431df8afae8d24b6a649b77b60bb715`, typed-hit/6 digest
`1a7ef8f654f0b4a4ce56180c64b19e5db39cc48a3dc05931bee7bec3dd9130c7`. Typed-hit/4 (`664076ca...`) and /5 (`a12ee642...`) digests, the 48 and 39 defence
scenarios (`462c994a...`, `d6f2bea7...`) are unchanged.

* PoB scenarios (39): 29 ok (typed-hit/5: 23), 8 allowed (7 Morning Star, the manual gem gate), 2 skipped. `bow_shot_aspd_crit`, `ice_shot_elemental_nodes` and the four spell
  added-damage scenarios are ok.
* Lexicon set (31): 14 ok (typed-hit/5: 10). `dagger_stab`, `bow_shot_class`, `spell_area_phys` and `spell_staff_final` are ok. Coverage of the 195 targets:
  40 applied, 155 unapplied (typed-hit/5: 0 applied). Causes of the 17 allowed scenarios: `docs/evidence/P07/lexicon-2e216b1/README.md`.

