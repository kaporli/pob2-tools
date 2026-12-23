# Jewels in allocated sockets (#247)

Rule: engine data and rules come from the game client. Path of Building (PoB) is a test oracle only.
`pob2opt/catalog/jewels.py` lets a build hold plain magic or rare jewels in allocated jewel sockets. Their mods go through the
gear path (`catalog.gear.item_modifiers`, the client stat lexicon of `gear_mods/2`, typed-hit/6) as an item in the slot `Jewel <graph id>`.
Evidence: `docs/evidence/P07/jewels-2e216b1/README.md`.

## Snapshot `catalog.jewels/1`

Read by `read_files` from the pinned client tables (schema digest pinned like the other snapshots); hash-pinned with `content_hash`.
`gear_mods/2`, `passives/2` and every other snapshot are unchanged: jewels are a separate snapshot.

* class `Jewel` (`ItemClasses`) and its bases (`BaseItemTypes`): id, name, tags, implicit mods, mod domain. 9 bases. The jewel mod
  domain is the `ModDomain` all bases agree on (11); the schema's `ModDomains` enumerator list is not used (its label at 11 is shifted).
* mods of that domain (`Mods`): 906. generation (`ModGenerationType` enumeration), families, spawn weights by tag, `RadiusJewelType`,
  granted effects, stats `[[stat id, [min, max]]]`.
* rarity limits (`Rarity`): prefixes, suffixes and mods of Normal, Magic, Rare, Unique.
* sockets: every `PassiveSkills` row with `IsJewelSocket` (68), by graph id, with `IsAnointmentOnly` and `PassiveJewelSlots.SinisterJewelSocket`.
* `stat_text`: the client text of every stat on those mods, as in `gear_mods/2`.

`jewels.load(snapshot, digest)` refuses a snapshot whose digest differs ("invalid or stale jewels snapshot"). `DamageReplay(..., jewels=(snapshot, digest))`
also refuses a snapshot from another Steam build than the passives snapshot, or one with a socket that is not a passive node. It needs typed-hit/6
snapshots (it reads stat text through the gear lexicon path).

## Use

```python
Build(..., nodes=(..., 26725), jewels=({"node": 26725, "base_id": "Metadata/Items/Jewels/JewelStr", "rarity": "Rare",
                                       "mods": [{"mod_id": "JewelAttackDamage", "values": [12]}]},))
```

`HitRequest.jewels`, `Build.jewels` and `defences(..., jewels, jewel_index)` default to `()`. Without jewels no code path changes: a build
without jewels gives the same results with or without a jewels snapshot (the same digest when the pins are the same); the scorer's pins list `jewels` only when its hash is given, so `Score.digest` differs from earlier runs only by that pin entry.

## Legality (each failure is a refusal with the reason, never a zero)

* socket: the node is a passive node, flagged `IsJewelSocket`, not sinister and not anointment-only, in the allocated nodes, and holds one jewel. Reasons: `node N is unknown`,
  `node N is not a jewel socket`, `socket N is not a tree socket (sinister or anointment-only ...)`, `socket N is not allocated`, `socket N holds more than one jewel`.
  Six flagged nodes are both sinister and anointment-only (`voices_jewel_slot1` to `5`, graph ids 62152 26178 23960 39087 3367, and `DeliriumAnoint_ZarokhsGift_` 11184): they come from the Voices unique or an anoint,
  not from the tree, and are refused. 62 tree sockets remain.
* base: a plain base only. Refused: a base with an implicit mod or a `*radius_jewel` tag (Time-Lost jewels: radius), and a base tagged
  `not_for_sale` (Timeless and Diamond: timeless, unique-only).
* rarity: Normal, Magic or Rare. Unique is refused here; the opt-in below reads it.
* mod: must be in the jewel domain, a prefix or suffix, not radius-tied (`RadiusJewelType` other than the value every plain-base mod has), without granted effects, with a
  positive spawn weight on the base (first listed tag the base has, `default` always matches), no family twice, values inside the client range.
* counts: at most the prefixes, suffixes and total mods of the `Rarity` row of the jewel's rarity. Minimums (`MinMods`) are not enforced: a scenario may list only some of a jewel's mods, and an under-rolled rare is a subset of a legal one (tested).
* worn items cannot use the slot `Jewel <node>`: `item_modifiers` refuses it unless `catalog.jewels` passes `jewel_slots=True` ("jewel slots go in jewels, not items").

A mod is modeled when some plain base can roll it: 158 of 906. The rest: 472 unique-generation mods, 214 radius mods, 51 that spawn on no plain base,
11 corrupted-generation mods. Of the 158, 148 have every stat read by the client stat lexicon. A stat the lexicon cannot read (10 stats: 8 `variants differ in wording`,
2 `text is not a sentence shape the grammar reads`) is listed in `refused` and counts against coverage exactly like an unread gear stat; the mod's other stats apply.

## Model choices and uncertainty (#117, #135)

* The socket rule is the client fields above. PoB's tree 1_0 has 66 sockets: the 6 restricted nodes (PoB does not exclude them) and 60 of the 62 client tree sockets. The two client tree sockets PoB lacks are
  `AscendancyWitch3Notable1` and `jewel_slot2019`. `AscendancyWitch3Notable1` (Crystalline Phylactery) is an ascendancy notable flagged `IsJewelSocket`: it stays a socket here, and whether its ascendancy is taken is
  the passives layer's job, not checked here (the node must only be in the allocated nodes). Whether its socket works in game is unverified.
* PoB comparison (`docs/evidence/P07/jewels-2e216b1/README.md`): 102 of 103 variants equal PoB. The one difference is a refused stat: Damage Penetrates Fire Resistance has no row (it is listed and counted against coverage), so an enemy with fire resistance takes more damage in PoB than in the engine.
* Connectivity of the allocated nodes is not checked here, as for every node list in the engine.
* The `Rarity` table gives 3 prefixes, 3 suffixes and 6 mods for Rare. It is not jewel specific. If the game limits jewels more tightly (not read from a client table), the engine accepts more than the game does.
* The spawn rule (first matching tag) is the engine's reading of `SpawnWeight_Tags` and `_Values`, not a client formula. Item level and mod level are not checked.
* Corrupted jewels (the 11 corrupted-generation mods) and the abyss jewel class (no bases in this build) are out of scope. Plain jewels roll no maximum life, flat resistance or critical chance mod in this build, so
  those kinds are covered by the unit tests only; maximum resistance, critical damage bonus, attack and cast speed, increased damage, armour, evasion, energy shield and accuracy are compared with PoB.

## Audit

`scripts/check_jewels.py` rereads the client and prints the counts above with their reasons, requires the pinned digest and a second identical capture, and checks the pairing with the passives snapshot.
`scripts/check_jewels_pob.py` (dev only, with `scripts/pob_jewel_runner.lua`) compares scored builds with and without jewels against PoB 0.26.0 (2e216b1).

# Unique and radius jewels (#380, opt-in)

`from_client(hashes={"jewels": ..., "unique_jewels": ...})` (`catalog/unique_jewels.py`, `combat/unique_jewels.py`). The rule id gains
`+unique-jewels` when the build has jewels. Without the hash nothing changes. RVAs are of build 27491293. Client run and coverage:
`docs/evidence/UNIQUE-JEWELS/README.md`.

```python
{"node": 26725, "base_id": "Metadata/Items/Jewels/JewelStr", "rarity": "Unique", "name": "Megalomaniac",
 "mods": [{"mod_id": "...", "values": [...]}], "corrupted": False, "conquered": [{"node": 1, "passive": "...", "values": [...], "additions": [["...", [...]]]}]}
```

`apply` turns the jewels into a copy of the passive index: every passive in a radius gets its new stats, what a jewel gives lands on its
socket node, and the build goes on without jewels. A stat then scores on a jewel where it scores on a passive, in every score method.
Magic and rare jewels, Time-Lost bases of one attribute and radius affixes included, go the same way when the opt-in is on. The Time-Lost
Diamond is refused for them like the Diamond (both carry every attribute tag and `not_for_sale`).

## Snapshot `catalog.unique_jewels/1`

* `Data/PassiveJewelDistanceList.pjd` (readers RVA 0xad97e0, 0xad9830): for 68 sockets and 38 keystones every passive within 2,015 with its
  distance. No position is worked out.
* Unique mods of the item and unveiled domains that name a jewel or grant to passives in radius (`Mods`, `RadiusJewelType` 1 small, 2 notable).
* `PassiveJewelRadii`, `PassiveJewelTransformations`, `PassiveJewelNodeModifyingStats` (its four unnamed flags read from the file: replaces, small,
  notable, keystone), `UniqueJewelLimits`, the names of the unique stash's jewel tab, `SkillGemsForUniqueStat`, the attribute choices
  (`PassiveSkillVariants`), the four `AlternateTree` and `AlternatePassive` tables, `PassiveTreeJewelDistanceMultiplier`.

## Rules

* Radius (RVA 0x2b73260, 0x2b735e0): base radius x 0.84, cut; both ends in. A ring uses its row's outer and inner radius. Increased radius reaches
  jewels that are not unique (0x22bafc0). Sockets and class starts are never changed (0x22becd6).
* Order (0x22bc990, 0x22bce20): every jewel changes the passives in its radius from their original stats; then every jewel counts.
* Transformed stats (0x22bf535 to 0x22c5bd0): the passive loses one stat and gains another; Energy Shield to Armour and Life to Mana double. An attribute
  stat that ends up with the same attribute twice doubles (0x22c5580). Resistance also granting block adds a percent of it, the charge ones all of it.
* Effect (0x22c54e0, 0x22b9510): percents add up, one single precision multiplication, cut; flags and unscalable stats keep their value; keystones are out.
* Per attribute (0x22c82e8): allocated passives only. Thresholds (0x22c774a): allocated or not, 40 in all, also where the text says 50.
* Conquered (0x22c8dc0): the conqueror's row says per kind whether the passive is replaced and what is added; the conquered passive keeps nothing of any other
  jewel. Keystones, and small passives of all conquerors but Vaal, have one outcome. The others are drawn: the generator is seeded with the passive's id and
  `local_unique_jewel_break_timeless_jewel_calculators` (0x22cf25f), which is 0 in `Mods`: the real value comes from the server. The seed in the text has
  no other reader than the text (function 0x9ae5f0). So a drawn passive is declared in `conquered`, checked against the conqueror's rows and rolls; an
  allocated one that is not declared refuses the build.
* The Adorned (0x22bc4d0): corrupted magic jewels give more. Granted notables count once. Prism of Belief names an `Index` of `SkillGemsForUniqueStat`
  (0x290d420, key map 0x2842fd0; the first row is 1) and adds to that skill's level. Both stats reach `ClientScorer.raw_stats` under
  the jewel's socket (`passive:<node>`), one pair per jewel; the level rule is the gem level model's (#373).
* Crystalline Phylactery: its own stat `phylactery_can_only_contain_non_unique_jewel` (read at 0xb15880) refuses a unique jewel in its socket. The scale of its
  jewel is the ascendancy rule's (`combat.ascendancy`); it also counts for the folded jewel, once.
* Limits: `UniqueJewelLimits` by the declared name. Sinister sockets: at most as many as the Voices jewels grant.
* Tree check: passives allowed without a connection, and Split Personality's other class start, go to `TreeIndex.loose` and `extra_starts`.

## Model choices

* No client table links a unique's name to its mods: the build declares both, and any unique mod of the snapshot is accepted.
* `local_unique_jewel_notable_passive_in_radius_does_nothing` and `unique_jewel_grants_x_voices_jewel_sockets` have no reader in the executable
  (`scripts/check_unique_jewels.py --exe`) and no row in a client table but `Mods` and `ModType`: the rule is their text.
* `unique_jewel_grants_notable_hash_1` to `3` go through the code of passives a mod grants by id (0x2ad6230, called at 0x2ace9eb). That a notable the build already
  has counts once is a choice.
* `..._one_additional_maximum_lightning_damage_per_X_dex`: the client first adds the jewel's own stats to the socket's list, then the term plus
  what the list already holds of that stat (0x22c8385). So the maximum lightning damage on the jewel itself counts twice.
* Two jewels with the same attribute swap over one passive: each takes the passive's own attribute (0x22be720, 0x22c5580; the changes add up in one
  entry per passive, 0x2925680). 15 Strength becomes -15 Strength and 30 Dexterity.
* A refused jewel refuses the build in every score: `combat.unique_jewels.folded` wraps every public `ClientScorer` method that takes a build, and
  `score_trigger`, `score_triggered`, `score_empowered` and `score_impale`. A method that has no refusal of its own raises the reason. This also
  holds without the opt-in, with the default jewel rules.
* The spells of `score_trigger` need the passives and jewels of the source: they are one build.
* Passives applied to minions stop counting for the player. What the minions gain is not scored.
* An unallocated attribute passive has no attribute, so it counts for no threshold and is not copied.
* Refused: a passive in the radius of two timeless jewels, Zarokh's Gift (an anointed socket), Heroic Tragedy and Undying Hate notables that a jewel names by hash
  (`local_historic_jewel_override_*`, 0 in `Mods`).
