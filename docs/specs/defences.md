# Character defences (#252)

`combat/defences.py` `defences(index, class_name, level, nodes, items, passives, gear, resistance_penalty=-60,
rewards="all", weapons=())` returns Life, Mana, EnergyShield, Spirit, Armour, Evasion, `attributes`, `resistances` and
the source lists. It reads the shared stat tables with scope `"all"` (`collect`) and nothing in the hit model.
`index` is `class_base.load`; `passives` and `gear` are the passive and gear mod indexes; `weapons` is the
`project_weapons` list (needed when a weapon slot carries local stats).

Result: `Life, Mana, EnergyShield, Spirit, Armour, Evasion` (ints), `attributes {Str, Dex, Int}`,
`resistances {Fire, Cold, Lightning, Chaos: {total, max, capped, overcap}}` (PoB `ResistTotal`, max, `Resist`,
`ResistOverCap`), `applied` `(source, name, kind, value)`, `ignored` `(source, name, reason)` (hit rows and
weapon-class rows), `refused` `(source, stat, reason)` and `partial` `(source, stats)`.

## PoB formulas (2e216b1)

* Attributes: `class_base.attributes` (CalcPerform.lua 435-438; Str gives 2 Life, Int 2 Mana, 695-715).
* Life and Mana (CalcDefence.lua 74-103): `max(rnd(base * (1 + inc / 100)), 1)` in doubles. Life base = client
  base + 12 * level + 2 * Str + BASE rows; inc = INC rows. Mana base = client base +
  4 * level + 2 * Int + BASE rows; inc = INC rows. Spirit: base = BASE rows, INC rows. The taken campaign rewards
  (`rewards`, docs/specs/campaign-rewards.md) are BASE and INC rows in these sums.
* Armour, Evasion, EnergyShield (1378-1457, no conversion, gain-as, total or more): `max(rnd(base * (1 + inc / 100)), 0)`;
  Armour base = Armour and ArmourAndEvasion BASE, inc = their INC; Evasion also starts at 7 (CalcSetup.lua 976);
  EnergyShield uses EnergyShield rows.
* Resistances (925-973): total = `trunc(base * max(1 + inc / 100, 0))`, base = element BASE + ElementalResist BASE
  (elements) + penalty (CalcSetup.lua 980-982, default -60, ConfigOptions.lua 113) + the taken reward rows (resistance
  rewards are BASE rows). max = `trunc(min(90, 75 + <Type>ResistMax +
  ElementalResistMax))`; capped = `max(min(total, max), -200)`; overcap = `max(0, total - max)`. Chaos has no penalty.
* The penalty is one of 0, -10, ..., -60; anything else, a bool or a float is refused.

## Local defence mods on armour slots

On an item with armour data (Helmet, Body Armour, Gloves, Boots, a shield in Weapon 2) PoB's `calcLocal` takes the untagged
Armour, ArmourAndEvasion, Evasion and EnergyShield BASE and INC mods as local to the item (Item.lua 2610-2613, 2749-2763).
They scale its base defences. With the armour bases snapshot (`armour=`, docs/specs/armour-bases.md, #256) they are applied to the base; without it they are not modeled and produce no row: one `refused` entry per mod, reason
`item base defences not modeled`, stats joined by commas. `maximum_energy_shield_+%` and
`global_armour_evasion_energy_shield_+%` carry `{type = "Global"}` on items (ModParser 2622) and stay global. Defence mods on
rings, amulets and belts apply as global rows. `check_defences.py` fails a field PoB does not report unless
`--not-reported` lists it.

## MORE rows

MORE rows of Life, Mana, Spirit, EnergyShield, Armour, Evasion, ArmourAndEvasion and the attributes are summed as PoB does:
`round(base * (1 + INC / 100) * MORE)`, MORE the product over the names of `round(product of (1 + value / 100), 2)`
(ModDB.lua 254-290, CalcTools.lua 21-45, CalcDefence.lua 85, 1431-1442, CalcPerform.lua 435-438). MORE on resistances and
OVERRIDE rows stay listed as `not summed`. FLAG rows such as `gemling_double_basic_attribute_bonuses` stay unapplied.

## Not modeled, reported

Without `armour=` (#256 adds it): base armour, evasion and energy shield of worn armour pieces and shields (client base items are not read): each
Helmet, Gloves, Boots, Body Armour, and a Weapon 2 whose base is not a weapon, is in `refused` as
`item base defences not modeled`, with local defence stats. Also refused: block, deflection, conversion, gain-as,
regeneration, flasks, charms, conditional and per-count stats, `fire_and_cold`, `cold_and_lightning`,
`fire_and_lightning` resistance pairs, `resist_all_%` and `additional_maximum_all_resistances_%` (no PoB parse to
compare). PoB also gives Armour INC -25 to `armour_break_taken_+%` (node 50062); that stat stays refused here. Evade
chance, EHP, maximum hit and `PhysicalDamageReduction` are not computed.

## Audit

`python scripts/check_defences.py --install $game --tools $tools --class-base-hash H --passives-hash H --gear-hash H --armour-hash H --constants-hash H
--class-stats class_stats.json --pob-defences pob_def_raw.json --scenarios scenarios_in.json [--allow a,b] [--targets targets.json]`. Passive rows are the client lexicon's (passives.md); `--targets` reports per-stat coverage for the lexicon set.
Offline: `--passives-excerpt passives.json --client-stats client_stats.json --constants-snapshot constants.json --constants-hash H --gear-excerpt mods.json` instead of the client (class rows are then
stand-ins built from the naked PoB rows). Checks the 50 naked rows and the 39 scenarios of `runs/defence-excerpt`
(fields in the script docstring), exactly; a failure prints the applied, ignored, refused and partial sources.
Weapons are placeholders (no defence depends on the base). Offline result: 50 naked rows and 39 of 39 scenarios equal.
None of the 39 scenarios has a defence source, so item and node defence stats are covered by the stat parity checks
(`check_passives.py`, `check_gear.py`) and unit tests, not by PoB totals.
