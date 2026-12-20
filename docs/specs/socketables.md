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
* **Bonded**: the string `ItemDisplayShamanOnly` is "Bonded:". The keyword `ShamanOnlyMods` ("Bonded Modifiers"): "Some modifiers on Runes and
  Idols are available only to players who have allocated the Shaman's Wisdom of the Maji Ascendancy Notable". That notable is
  `AscendancyDruid2Notable8` (graph id 42253), the one node with the stat `ascendancy_shaman_gain_additional_socketable_mods` ("Gain the Bonded
  modifiers on Runes and Idols"). So Bonded lines apply to Runes and Idols when an allocated node has that stat, and never otherwise. The client
  has Bonded stats on no Soul Core, Abyssal Eye or Congealed Mist (checked at capture). A Bonded line that is not active is listed in
  `inactive` (`Collected.inactive`), never dropped silently.
* **Effect**: `SoulCoreTypes.EffectStat` is `local_rune_effect_+%` for Rune and `local_soul_core_effect_+%` for SoulCore. Such a mod on the
  worn item scales every stat (Bonded too) of the cores of that type on that item by `(100 + sum) / 100`. The client gives no rounding rule, so a
  result that is not a whole number is refused (reason in `refusals`). Idol, Abyssal Eye and Congealed Mist have no effect stat.
* **Limits**: `SoulCores.Limit` to `SoulCoreLimits`. The client gives the count and a text; how a limit is shared is this engine's reading of the
  text, not a client statement: a limit with name text (`AncientAugment`, `AldursLegacyLimit1`) is shared by every core that has it, a limit with no
  text (`GenericLimit1`) is the core's own. Counted over all worn items; an item above the limit raises. `SoulCores.TierHigher` (Lesser, normal, Greater
  tiers of one rune) is not read: whether a limit spans the tiers is unverified.
* Refusals (raise): a core in jewellery without `CanSocketInJewellery`; in an item marked `"unique": true` without `CanSocketInUniqueItems`; an unknown
  core or base; a core with no `SoulCoreStats` row for the item's class (the client: "Rune cannot be Socketed in this Item Class"); more cores than sockets;
  more sockets than the class maximum. An item marked `"corrupted": true` is not held to the class maximum: the real seed item (Decree of Loyalty,
  twice corrupted body armour) has 3 sockets against a client maximum of 2, and what adds the socket is not read from the client (the stat
  `local_extra_socket` exists; its source on an item was not found). Not read: `RequiredLevel`, `IsSocketBound` and `CanSocketInCorruptedSanctified` (they limit how a core
  gets in, not what it gives), the mods "this item gains bonuses from socketed soul cores as though it was also a ..." and
  `local_socketed_augments_have_no_effect` (they go through the gear path as any other stat and are refused by the lexicon when it has no rows).

## Application (opt-in)

`catalog.gear.item_modifiers(items, index, weapons, scope, bonded=)`: an item may carry `"soul_cores": [base item ids]` (the key the uptime path
already reads), `"sockets": n`, `"unique": true`. With `index.socketables` (a `catalog.socketables.load(snapshot, digest)` result) the cores' stats go
through the same dispatch as a mod's: a weapon local stat (`local_physical_damage_+%`, added damage, ...) joins the weapon block, a local armour stat
is the item's own row, everything else is the client stat lexicon's row (own `derived` of the snapshot), and what the lexicon cannot read is a
refusal with its reason. Sources are `item:<slot>:socket<n>:<core id>` (and `:bonded`). `combat.modifiers.collect` sets `bonded` when an allocated
node carries the gate stat. Consumers of `collect` read the cores: the hit replay (`damage_replay`), `defences` and the whole-build score. The mana model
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

`scripts/check_socketables_pob.py` against PoB 0.26.0 (headless, `runs/p12-dev`): see the evidence README for the rows and counts. Known differences, all
on the PoB side: PoB gives nothing on jewellery, quiver and fishing rod (engine-only, `CanSocketInJewellery`); PoB keys the `Sword` category rows by an
item type that does not exist, so One Hand and Two Hand Swords get none of them; PoB scales a rune's Strength by a fractional effect (9 x 125% = 11.25)
where the engine refuses the line.
