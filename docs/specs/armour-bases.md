# Armour item base defences (#256)

Worn armour pieces (Helmet, Body Armour, Gloves, Boots, a shield or focus in Weapon 2) add their base defences,
scaled by their own local mods, to `combat.defences.defences`. PoB 0.26.0 (2e216b1).

## Reader and snapshot

`read_tables(root, tools, armour=True)` runs `scripts/chayula_dat.mjs --armour`, a superset of `--base`; the output
of every other flag is unchanged. It adds client `ArmourTypes` with columns `BaseItemType` (row of `BaseItemTypes`),
`Armour`, `Evasion`, `EnergyShield`, `Ward` (the names PoB reads in Export/Scripts/bases.lua 328-350). The item class
is `BaseItemTypes.ItemClass` -> `ItemClasses.Id`.

`catalog.armour_bases` (`catalog.armour_bases/1`): `capture(install, tools)`, `load(snapshot, hash)` (index by base
id), `find(index, key)` (id, else unique name; an ambiguous name raises). Per base: `id, name, item_class, armour,
evasion, energy_shield, ward` (non-negative ints, bool refused). `python -m pob2opt.catalog.armour_bases --install
--tools` prints the build and the hash.

## Local armour block (`defences.item_defences`)

Item.lua `calcLocal` (2610-2637) removes untagged flag-0 BASE and INC mods from the item's list; 2748-2785 then gives
`defence = round(flat * (1 + inc / 100) * (1 + quality / 100))`:

* Armour: flat = Armour BASE + base.Armour + ArmourAndEvasion BASE (2749-2750, 2773); inc = Armour INC + ArmourAndEvasion INC.
* Evasion: flat = Evasion BASE + base.Evasion + ArmourAndEvasion BASE (2751, 2775); inc = Evasion INC + ArmourAndEvasion INC (2776).
* Energy Shield: flat = EnergyShield BASE + base.EnergyShield (2753, 2779); inc = EnergyShield INC (2780).
* `round` is floor(x + 0.5) (Common.lua 732). Quality must be 0 (an item `quality` other than int 0 raises).
  PoB's other local names (`EvasionAndEnergyShield`, `ArmourAndEnergyShield`, `Defences`, `*PerLevel`, Ward) have no
  row in this model and count 0. Ward is in the snapshot only.

## Character totals

CalcDefence.lua 1377-1442: per slot in the order Helmet, Gloves, Boots, Body Armour, Weapon 2, the item value is
multiplied by the global `1 + inc / 100` (no rounding), then the global base times the same factor is added, then
the total is rounded once. `defences(..., armour=index)`:

* known base, local rows applied, no refusal; global rows (including `maximum_energy_shield_+%` and
  `global_armour_evasion_energy_shield_+%`, tagged Global on items) unchanged;
* base not in the index: the item and its local mods stay in `refused` (`item base not in the armour bases snapshot`);
* base of a class the slot cannot hold (`armour_bases.SLOT_CLASSES`): raises;
* `armour=None`: as before (#255), every armour piece refused as `item base defences not modeled`.

Hit rules are untouched.

## Parity

`scripts/check_armour_bases.py --install --tools --armour-hash H --pob-src <PoB>/src` matches every `armour = {}` block
of `src/Data/Bases/*.lua` (key = client base id) with the snapshot: Armour, Evasion, EnergyShield, Ward, name and
item class. Prints comparable, mismatched, PoB only, client only. A mismatch or a PoB-only base fails.
`scripts/check_defences.py` takes `--armour-hash`: with the client the 8 `local_*` scenarios of
`docs/evidence/P07/defence-2e216b1` are expected to match (no `--allow`). A weapon slot holding a known armour
base (a shield) is a shield, not the placeholder weapon.

Unverified without the client: the `ItemClasses.Id` strings of `SLOT_CLASSES`, and the client stat ids of the hybrid
percent mods (`LocalIncreasedArmourAndEnergyShield3`, which PoB parses to `ArmourAndEnergyShield`): no row exists for
them in `catalog.passives`, so `local_body_armour_es_hybrid` stays refused or mismatched until that stat is mapped.
