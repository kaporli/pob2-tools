# Socketed runes, soul cores and Bonded lines (#321)

Rule: engine data and rules come from the game client. Path of Building (PoB) is a test oracle only (`scripts/check_socketables_pob.py`).
Opt-in: without a `catalog.socketables/1` snapshot attached to the gear index nothing changes (defaults, rule ids and pinned digests are as before).
Evidence: `docs/evidence/engine-runes/README.md`.

## Client sources (`pob2opt/catalog/socketables.py`)

* **Augments**: `SoulCores` (318 rows: base item, `Type`, `RequiredLevel`, `Limit`, `IsSocketBound`, `CanSocketInUniqueItems`,
  `CanSocketInJewellery`, `CanSocketInCorruptedSanctified`) and `SoulCoreStats` (539 rows). One `SoulCoreStats` row is one (core, category) pair:
  `Stats`/`StatsValues` are what the core gives on items of that category, `BondedStats`/`BondedStatsValues` its Bonded lines.
  `SoulCoreTypes`: Rune (226 cores), SoulCore (52), Idol (35), AbyssalEye (4), CongealedMist (1). All of them have the item class `SoulCore`.
* **Categories per item class**: `SoulCoreStatCategories.TargetItemClasses` lists item classes. Three categories have an empty list and
  are groups: `All` ("All Equipment"), `Martial Weapon` and `Armour`. The groups are read off the item metadata (`.it` files):
  * martial: classes under `Metadata/Items/Weapons/AbstractWeapon` whose name is one the keyword `MartialWeapon` lists (Axes, Bows, Claws,
    Crossbows, Daggers, Flails, Maces, Quarterstaves, Spears, Swords, Talismans, Traps). Fishing rods are not.
  * caster: the classes of the category `Caster Weapon` (Wand, Staff, Sceptre).
  * armour: classes under `Metadata/Items/Armours/AbstractArmour`: body armour, helmet, gloves, boots, shields (tower, buckler, targe, crest) and foci.
  * `All`: every class with `Sockets` metadata (quiver and fishing rod too). Jewellery (Amulet, Ring, Belt) only for a core with `CanSocketInJewellery`.
  `Martial Or Caster Weapon` and `Martial Weapon Wand or Staff` are the martial group plus their listed classes (their Display text names the
  Martial Weapon keyword or "Weapon"). Every other category is its class list.
* **A core applies every row whose category holds the item's class** (an `All` row and an `Armour` row both apply on a helmet; `Shield` and
  `Buckler` both apply on a buckler). Rows of the same stat from different rows or cores each give their own row.
* **Sockets per base**: `Sockets { socket_info = "n:min:weight ..." }` of the abstract item a base inherits from (`BaseItemTypes.InheritsFrom`),
  read for 1881 equipment bases. Read as sockets : minimum item level : weight. The class maximum is the largest n: 2 for body armour, bows,
  crossbows, quarterstaves, staves, talismans, traps and two-hand weapons; 1 for every other weapon, shield, focus, helmet, gloves, boots and
  the sceptre and wand; 6 for ring, amulet, belt and quiver. A `9999` minimum level (jewellery) means the count never rolls on a drop, so 6 is only
  an upper bound there. `local_item_max_sockets_+` mods on the item add to the maximum. The item's own count is `item["sockets"]` (default: the cores listed).
* **Bonded**: the string `ItemDisplayShamanOnly` is `[ShamanOnlyMods|Bonded]:` (quoted as the client writes it). The keyword `ShamanOnlyMods`
  ("Bonded Modifiers"): "Some modifiers on Runes and Idols are available only to players who have allocated the Shaman's Wisdom of the Maji
  Ascendancy Notable". Only a Rune or an Idol has Bonded stats in this client (checked at capture). There are **two gates**:
  1. the build: an allocated node with the stat `ascendancy_shaman_gain_additional_socketable_mods` ("Gain the Bonded modifiers on Runes and
     Idols"). That is the notable `AscendancyDruid2Notable8` "Wisdom of the Maji" (graph id 42253). It opens the Bonded lines of every Rune and Idol.
  2. the item: a socketed core whose row carries `local_non_fox_idols_gain_additional_socketable_mods` ("Other Idols socketed in this item gain
     the benefits of their Bonded modifiers"; the Fox Idol on body armour). It opens the Bonded lines of the other Idols in that item, not the
     Fox Idol's own and not a Rune's.
  A Bonded line that neither gate opens is listed in `inactive` (`Collected.inactive`), never dropped silently.
* **Effect**: `SoulCoreTypes.EffectStat` is `local_rune_effect_+%` for Rune and `local_soul_core_effect_+%` for SoulCore. Such a mod on the
  worn item scales every stat (Bonded too) of the cores of that type on that item by `(100 + sum) / 100`. The client gives no rounding rule, so a
  result that is not a whole number is refused (reason in `refusals`). Idol, Abyssal Eye and Congealed Mist have no effect stat.
* **Limits**: `SoulCores.Limit` to `SoulCoreLimits`. For the named limits the client states the sharing in the keywords `Ancient` and `AldursLegacy`:
  "You may not have more than one Augment of this type socketed at a time" (stored in the snapshot as `named_limits`). So `AncientAugment` and
  `AldursLegacyLimit1` are shared by every core that has them, counted over all worn items. `GenericLimit1` has no text and is the core's own limit
  (the client string `ItemErrorRuneLimit`: "You have reached this Rune's limit"). An item above a limit raises. `SoulCores.TierHigher` (the tiers of
  one rune) is not read: whether a limit spans the tiers is unverified.
* **Sockets above the class maximum**: the ceiling is the class maximum plus `local_item_max_sockets_+` mods; `local_has_X_sockets` ("Has N Sockets") sets
  the count when it is larger. An item may declare `"extra_socket": true` for one more. That +1 is a labelled engine choice: the client has the stat
  `local_extra_socket` ("Extra Socket") but no row of `Mods` carries it (`docs/evidence/engine-runes/mod-search.json`, `scripts/search_socket_mods.py`;
  the snapshot records `mods_with_stat: 0`), so the amount is not read from the client. The real seed item (twice corrupted body armour, class maximum 2) has 3
  sockets. Corruption alone adds nothing; more than one extra socket is refused.
* **Benefit as another class**: `local_item_benefit_socketable_as_if_helmet`, `_gloves`, `_boots`, `_body_armour` (implicits of specific amulet, ring and belt bases,
  and uniques) make the item take the rows of that class too. The core's `CanSocketInJewellery` still applies to the item's own class. `_shield` names no one class
  (a shield is four classes): it is refused with a reason and the own class is used.
* Refusals (raise): a core in jewellery without `CanSocketInJewellery`; in an item marked `"unique": true` without `CanSocketInUniqueItems`; an unknown
  core or base; a core with no `SoulCoreStats` row for the item's class (the client: "Rune cannot be Socketed in this Item Class"); more cores than sockets;
  more sockets than the ceiling above. Not read: `RequiredLevel`, `IsSocketBound` and `CanSocketInCorruptedSanctified` (they limit how a core
  gets in, not what it gives), and `local_socketed_augments_have_no_effect` (it goes through the gear path as any other stat and is refused by the lexicon when it has no rows).

## Application (opt-in)

`catalog.gear.item_modifiers(items, index, weapons, scope, bonded=)`: an item may carry `"soul_cores": [base item ids]` (the key the uptime path
already reads), `"sockets": n`, `"unique": true`. With `index.socketables` (a `catalog.socketables.load(snapshot, digest)` result) the cores' stats go
through the same dispatch as a mod's: a weapon local stat (`local_physical_damage_+%`, added damage, ...) joins the weapon block, a local armour stat
is the item's own row, everything else is the client stat lexicon's row (own `derived` of the snapshot), and what the lexicon cannot read is a
refusal with its reason. Sources are `item:<slot>:socket<n>:<core id>` (and `:bonded`). `combat.modifiers.collect` sets `bonded` when an allocated
node carries the first gate stat; the second gate is read per item. Consumers of `collect` read the cores: the hit replay (`damage_replay`), `defences` and the whole-build score. The mana model
(`mana_model.raw_stats`) and the uptime path read stats from the gear index and the charge sources snapshot directly, so socketed cores do not reach them
through this path (the uptime path keeps reading `item["soul_cores"]` from `catalog.charge_sources`; the two do not overlap).
`partial` follows the mod path: a source is listed only when some of its stats gave rows and others were refused. `ClientScorer.from_client(..., hashes={"socketables": digest})` attaches the snapshot; the rule id gains `+socketables`.
Without the snapshot a listed core is reported in `inactive` and gives nothing.

## Importer (`scripts/socketed_import.py`)

PoB item text (`Sockets: S S`, `Rune: <name>`, `Corrupted`; names map to core ids, `None` is empty; checked on the seed export, whose
body armour resolves to Panther Idol, Fox Idol and Soul Core of Tacati) and GGG character items (`socketedItems[].baseType`, `sockets[].type`,
`frameType == 3` for a unique, `corrupted`; these follow the fields PoB's importer reads, no real character json is in the repository: unverified). A name with no core is `unresolved`. `{rune}`-tagged lines (including `Bonded:`) are the cores' display and are dropped
from mod matching (`mod_lines`); `attach` adds `soul_cores`, `sockets` and `unique` to the scorer item.

## Oracle

`scripts/check_socketables_pob.py` against PoB 0.26.0 (headless, `runs/p12-dev`): the lines PoB lists for a core are compared with the lines the client text
gives for the engine's rows (the wording, so the stat identity, with its numbers; line breaks ignored). See the evidence README for the rows and counts. Known differences, all
on the PoB side: PoB gives nothing on jewellery, quiver and fishing rod (engine-only, `CanSocketInJewellery`); PoB keys the `Sword` category rows by an
item type that does not exist, so One Hand and Two Hand Swords get none of them; PoB scales a rune's Strength by a fractional effect (9 x 125% = 11.25)
where the engine refuses the line.
