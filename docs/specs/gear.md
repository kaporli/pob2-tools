# Gear affix modifiers (#238)

`pob2opt/catalog/gear.py` turns worn items into modifier rows (same shape as the
passives, #237) and per-weapon local blocks that the hit model (#239) applies to
the weapon base. It reads the client `Mods` and `Stats` tables only. Values must be
exact integers (bool refused). Nothing is wired into `combat/*`.

## API

* `project_item_mods(tables)`: `{mod_id: {id, level, granted, stats: [[stat_id, [min, max]]]}}`
  for `Domain == 1` mods (every mod in PoB's item list has domain 1). Stats come
  from `Stat1..Stat8` and `Stat1Value..Stat8Value` (`[min, max]`).
* `item_modifiers(items, index, weapons)`: `{"rows", "local", "refusals"}`.
  `items` is `[{slot, base_id, mods: [{mod_id, values: [int per stat]}]}]`.
  `weapons` is the `project_weapons` list; a base is a weapon when its `base_id` is listed
  and its slot is `Weapon 1` or `Weapon 2`.
* `classify(stat_id)`: refusal reason, or `""` when modeled (global or local).
* `pob_local(block)` and the PoB mod translation `pob_row` moved to `scripts/pob_oracle.py` as `pob_local` and `pob_gear_mod_row` (#259, #267).

Slots: `Weapon 1, Weapon 2, Helmet, Body Armour, Gloves, Boots, Amulet, Ring 1, Ring 2, Belt`.

Input errors raise `ValueError`: unknown slot or mod, a slot worn twice, a mod repeated on
an item, a granted-effect mod, a wrong value count, a value outside the client range,
an unpaired added-damage min/max, and a modeled local stat on a non-weapon (a ring,
or a shield in `Weapon 2`). Unmodeled stats are returned as refusals.

## Global rows

`{source, stat, name, kind, value, damage_types, tags_required, keywords_required}`.
`source` is `item:<slot>:<mod_id>`. The rows come from the client stat lexicon (`gear_mods/2`); the hand table that preceded it is `scripts/pob_stat_table.py`, a test reference.
Templates (ModFlag to `tags_required`, KeywordFlag to `keywords_required`)
are the passives ones, reused as is.

## Local weapon block

One per weapon slot in `local[slot]`, built only from client `local_*` stat ids, summed
over the item's mods, in client units:

| field | stat |
| --- | --- |
| `added[type] = [min, max]` | `local_minimum/maximum_added_<physical, fire, cold, lightning, chaos>_damage` |
| `physical_increase` (%) | `local_physical_damage_+%` |
| `crit_bp` (basis points, hundredths of %; #239 converts) | `local_critical_strike_chance` |
| `crit_increase` (%) | `local_critical_strike_chance_+%` |
| `attack_speed_increase` (%) | `local_attack_speed_+%` |
| `accuracy` | `local_accuracy_rating` |

`sources` lists the contributing `item:<slot>:<mod_id>`. Local stats never produce
global rows.

### Order #239 must follow (PoB `Classes/Item.lua`, `BuildModListForSlotNum`)

1. Attack rate (2505-2506): `AttackSpeedInc` = sum of local Speed INC; rate =
   `round(base rate * (1 + inc / 100), 2)`.
2. Damage per type (2515-2516): `min = base min + added min`, same for max. Base ranges
   come from the weapon base (`catalog/implicits.py` `weapon_ranges`).
3. Physical only (2518-2529): `round(min * (1 + physical_increase / 100) * (1 + quality / 100))`,
   same for max. Elemental types would scale by local elemental increases (2526, not modeled);
   chaos is not scaled.
4. Crit (2540): `round((base crit + crit_bp / 100) * (1 + crit_increase / 100), 2)` in percent.
5. Accuracy (2545-2553): PoB keeps local accuracy as a global BASE mod conditional on the
   weapon attacking (`MainHandAttack` or `OffHandAttack`). It is not folded into the weapon.

Quality is item state, not an affix, and is not modeled here.

## Defence stats and scope (#251)

The global stat table now also holds the defence and weapon-class stats of `passives.md`. `item_modifiers(...,
scope="all")` models them; `scope="hit"` (what `combat.modifiers.collect` passes) refuses them as before. A mod whose
modeled stats are all defence stats is not refused whole by a damage-reason refusal: its modeled stats apply and it is
in `partial`. Local armour, evasion and energy shield, and the base type's own defences, stay unmodeled.
`check_gear.py` compares 734 defence rows and 658 hit rows on 1534 rolls, 0 mismatched.

## Hybrid mods

A mod with modeled and refused stats is refused whole (no rows, no local entries) when a
refused stat has a damage reason (conversion, extra or added damage; critical or damage with
unmodeled scope; condition or enemy state; scaled per count or stat; penetration; unmodeled
stat). It is listed in `refused_mods` as `partly modeled damage mod`. With only other
refusals (defence, ailment, minion, ...) its modeled stats apply and `partial` maps its
source to the refused stats.

In scope `"all"` the same rule holds when the mod also has hit rows or local stats: a hybrid mod with a refused damage
stat is refused whole, including its defence part (conservative). A mod whose modeled stats are all defence stats is never
refused whole: its defence rows apply and an unmodeled stat of any reason makes it `partial`.

## Refusals

A stat outside both tables is refused with the passives reason labels (`classify`):
display only, map or league mechanic, condition or enemy state, scaled per count or
stat, weapon specific, minion companion or ally, conversion extra or added damage,
ailment buildup or status, defence resource or recovery, penetration, area duration
cooldown or movement, critical or damage with unmodeled scope, else `unmodeled stat`.
Local stats not in the table (local crit multiplier, armour, evasion, energy shield,
requirements, block, sockets, leech) land in those reasons. With the opt-in item properties (`docs/specs/item-properties.md`, #352) attribute
requirements, stats per socket filled or corrupted item and alternate weapon quality are read. PoB-side refusals match
passives (`condition`, `multiplier`, `per stat`, `unsupported flag/keyword`, ...).

## Snapshot

`python -m pob2opt.catalog.gear --install $game --tools $tools` prints the build and the
content hash of a `catalog.gear_mods/2` snapshot (`schema`, `sources`, `mods` sorted by id, `stat_text`). `catalog.gear_mods/1` is retired.
`load(snapshot, digest)` returns `{mod_id: mod}` and refuses a wrong schema or hash with
`invalid or stale gear mods snapshot`.

## Parity check

```powershell
python scripts/check_gear.py --excerpt mods.json --pob pob_item_mods.json --pob-flags pob_flags.json
python scripts/check_gear.py --install $game --tools $tools --gear-hash $hash --pob pob_item_mods.json
```

Prints the records digest, coverage by reason (mods and stat occurrences) and, with
`--pob`, rolls each modeled mod at minimum and maximum and compares: global rows by
name, kind, value, damage types, tags and keywords; local entries against PoB mods that
`calcLocal` would take as local (exact flags, no keyword flags, no tags). Exits 1 on any
mismatch; a mod PoB could not parse is counted as `PoB unparsed` and fails, never as drift.
The reverse check lists PoB mods left over on fully modeled mods; each needs an `EXTRA_OK`
entry (only the `All` attribute sum) or the run fails. `--allow-drift` excuses value and absent-stat drift only. Stats that modeled
mods use but PoB's item list never exercises are listed as not compared.

## Reviewed snapshot

Steam build 27491293: gear mods hash (`gear_mods/2`)
`188fa6d2bc309a14a9ac403fc2868581c096bff8476d9123cda26a1155851af8`; the retired `gear_mods/1` hash was `e7b55cc8446cace9653a3be96bbdd80adbd407b2159ff9b934f628acf49e3dbe`. Audit records digest
`95d7ae8ba3b199d13ab6fe61f4ff0cf32017fb5236084148a072e6c1476b7cdd`. The seven modeled global
stats that PoB's item list never exercises share their templates with passive stats compared
against PoB's tree parse (#237).
