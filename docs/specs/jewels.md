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
* rarity: Normal, Magic or Rare. Unique is refused (its stats, radius and conversion effects are out of scope).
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
