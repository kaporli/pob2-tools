# Item properties (#352, opt-in)

Parent #80, #23; the "item properties" package of the coverage map (#324). With `hashes={"item_properties": H}` in `from_client` the gear index
gains `GearIndex.itemprops` (`catalog.item_properties/2`; `/1` still loads and refuses the rules that need the new fields) and the scorer reads the item properties below. Without it nothing changes: `score()` and
every pinned digest are as before. Rule id suffix `+item-properties`. Evidence: `docs/evidence/item-properties/`. Spec of the item layer: `docs/specs/gear.md`.

## What is client data

| Item | Source |
|---|---|
| Base attribute requirements (Strength, Dexterity, Intelligence) of every armour and weapon base | `AttributeRequirements` by `BaseItemTypes.Id` (1788 rows; jewellery has none); level: `BaseItemTypes.DropLevel` |
| An item can be worn only when the character meets its requirements | KeywordPopups `Attributes` ("meet requirements to use Equipment and Gems"); `MtxEquipErrorLackingStats` "Stat requirements not met" |
| What a requirement stat does | stat text of `local_{strength,dexterity,intelligence}_requirement_+` (and `+%`), `local_strength_and_intelligence_requirement_+`, `local_attribute_requirements_+%`, `local_requirements_%_to_convert_to_*`, `local_no_attribute_requirements`, `global_item_attribute_requirements_+%`, `global_equipment_no_attribute_requirements`, `ignore_attribute_requirements_for_gloves`, `ignore_strength_requirements_of_weapons_equipped_in_main_hand` |
| A stat per Socket filled, per Corrupted Item Equipped, if no or if all Equipped Items are Corrupted | the stat's own text: it ends with the count it scales with, and the text before that is what one count gives. The ending is checked at capture, so a changed text refuses the snapshot. The effect of one count is read by the stat lexicon from the stripped text, like any other stat |
| Martial and melee weapons | `BaseItemTypes` class, `ItemClasses` flags, `ItemClassFlags` (rows 0 martial, 2 melee); the executable's class test is a bitmask over those rows (0x2b56e70) |
| Support gem colours | `SkillGems.GemColour` (1 Strength, 2 Dexterity, 3 Intelligence, 4 none) by support effect |
| Which sockets count: runes and soul cores | the stat id (`per_rune_or_soul_core`); the text says "Socket filled". `SoulCoreTypes` has `Rune` and `SoulCore` apart from `Idol`, `AbyssalEye`, `CongealedMist` |
| Alternate weapon quality: N from "per N% Quality"; "Quality does not increase Damage / Defences" | stat text (`local_critical_strike_chance_+%_per_4%_quality`, `local_attack_speed_+%_per_8%_quality`, `local_quality_does_not_increase_damage`, `local_quality_does_not_increase_defences`) |
| Level requirement stats | `local_level_requirement_-` text "{0:+d} reduced Level Requirement" (stat_descriptions.csd:33137); `local_level_requirement_+` (mods ReducedLevelRequirementUniqueRing25, ReducedLevelRequirementUnique__1, __2_) and `local_level_requirement_override` (IterExsiliumRequiredLevel = 90, two hand wraps implicits) have no text; their meaning is read from the executable (below) |
| The effect of Socketed Augment items | stat text of `local_socketed_items_effect_+%` |

Stats other opt-in readers already consume are claimed in the map: `catalog.socketables` (`local_item_max_sockets_+`, `local_has_X_sockets`, the five
`local_item_benefit_socketable_as_if_*`, `local_rune_effect_+%`, `local_soul_core_effect_+%`, the idol unlock) and `catalog.item_quality`
(`local_maximum_quality_+`, `local_maximum_quality_is_%`).

## Engine rules

* **Requirements** (`combat/item_requirements.py`, in `ClientScorer._score_one` after the defences are known). Per item: base (client table), then the
  conversion stats (a share of each other attribute's base moves to the target), then the flat additions, then the item's own increases, rounded down and at
  least 0. Then, from the executable (0x29186a0, rounding 0x65fcc0): the global increases, with `global_weapon_attribute_requirements_+%` in the same sum for a
  martial weapon and times 3 for a martial weapon with Giant's Blood, rounded to the nearest whole number (half up), at least 0. The products are single precision floats
  ((100 + increases) / 100 x requirement x 3 or 1, then + 0.5 and down): 90 at -35% is 58, not 59. `local_no_attribute_requirements`, `global_equipment_no_attribute_requirements` and
  the gloves ignore stat give zero. A worn armour or weapon base missing from the table refuses (jewellery has no row and asks nothing).
  The check (0x210c9d0) compares each attribute with its own requirement. On a melee weapon (0x210d0b0: martial and melee flags)
  `ignore_strength_requirements_of_melee_weapons_and_skills` drops the Strength requirement, and `strength_can_satisfy_...` (`dexterity_can_satisfy_...`) lets
  Strength (Dexterity) meet any attribute's requirement. The character's attributes are those of the
  defence model (`defences()["attributes"]`). Any unmet requirement refuses the build with the slot, attribute, need and have.
  Stats that cannot change it do not refuse: `take_physical_damage_equal_to_%_total_unmet_strength_requirements_on_attack`
  is zero (an unmet requirement already refuses), Tabula Rasa's stat is read as no requirement (its id; no client text).
* **Counts the gear fixes** (`combat/equipment_counts.py`): body armour worn, unique items, items with a Fire, Cold or Lightning Resistance modifier (by the client's mod tags), connected and socketed
  support gems by colour. They join the declared conditions and counts; a declared count wins. "10 red" and "5 red, green and blue" supports take more than one
  skill, whose supports are known only from the buffs or spirit opt-ins: partial.
* **Soul Cores "as well"**: `local_soul_core_gain_benefits_from_{helmet,gloves,boots,sceptre}_as_well` adds the rows a socketed Soul Core gives in that class.
* **Level requirement** against the character level, for every worn item (jewellery too): the executable's rule, `max(0, level_requirement_override)` if the
  override stat is non-zero, else `max(DropLevel, floor(4/5 x highest mod level)) + local_level_requirement_+ - local_level_requirement_-`, at least 0.
  `evaluation/legality/checks.py` `check_item_requirements` works on an imported item context (equipped entries with declared requirements) and is not
  reused: the score has no such context, only the item's base id and mods.
* **Per Socket filled** (`catalog/gear.py`): the rows of the stripped text, with the value multiplied by the runes and soul cores socketed in the item.
  Idols and other types do not count. Without a socketables snapshot, an item with cores refuses these stats.
* **Per corrupted item**: the same with the number of worn items with `"corrupted": true`; "if no" and "if all" are one or zero.
* **Alternate quality**: the local weapon stat `floor(value x quality / N)` (crit chance increase, attack speed increase). The quality stat that does not increase damage
  or defences gives zero quality of that kind in `item_quality.limit` (the weapon's physical multiplier, the armour's defence multiplier).
* **Effect of socketed items** adds to the scale of every core type of the item.

## Refused, with the client reason

`catalog.item_properties.REFUSED`, `QUALITY_NO_TARGET`, `MISREAD` carry each reason; the coverage map shows it. In short: weapon range (no
scorer number uses reach; `local_weapon_range_+` and the per-quality range); socketed gem levels (the build's gems are not socketed in items);
catalyst and gem quality; weapon swap speed; the crafting-only stats (`local_item_allow_modification_while_corrupted`, forced corruption outcomes);
accuracy, elemental damage and area per quality (the weapon block has no field for them); `local_resist_all_elements_+%_per_...` and the per-socket
life regeneration (the lexicon grammar does not read the stripped text); the per-socket reduced critical bonus (the text is about hits against you and the lexicon
would read the player's own); all resistances and Divinity per corrupted item and rarity per socket (rows are produced, no consumer reads them).

Mis-filed in this package by the family regex (their text says trigger, corrupted blood, body armour, stone skin, warcry): `generic_ongoing_trigger_*` (47 units),
`*_corrupted_blood*`, `body_armour_grants_*`, `stone_skin_*`, the warcry stats. They belong to other packages and are untouched.

## Model choices (#135)

Not client values; each is a choice of the engine:

1. **How an item's own requirement stats combine.** The client gives the base table and the stat texts, not the order. The engine converts, adds, multiplies by the
   item's increases and rounds down. The global increases follow the executable (above).
2. **Quality in steps.** "per 4% Quality" is read as `floor(value x quality / 4)`, not as whole steps of 4. The client does not say; PoB does the same for crit and attack speed.
3. **Idols do not count as filled sockets.** The stat id names runes and soul cores; the text says "Socket filled".
4. **An unmet requirement refuses the build** instead of removing the item. The client says the item cannot be worn, not what the score of a build with it should be.
5. **Level requirement.** The data has no rule. The executable does (disassembled, `PathOfExileSteam.exe` 27491293, the item requirement function at 0x142907d47 to 0x14290825c): the stat read at `mov edx, 0x3307` (exe index 13063 = `local_level_requirement_override`, data row 13062) is returned when non-zero (clamped at 0); otherwise the item's value starts at the maximum of the base term and `mod level x 4 / 5` (`shl ecx, 2; mul 0xcccccccd; shr edx, 2`, rounded down) over the item's mods, then `local_level_requirement_+` (`mov edx, 0x95b` = 2395, data row 2394) is added and a negative result becomes 0. `local_level_requirement_-` (data row 229) is read elsewhere (0x141cbde0c, 0x1421e966b, 0x142fd5da7) and is taken here as the reduction its text says. **Engine choices:** that the base term is `DropLevel`, that the mods counted are those the item lists (no implicits, runes or fractured scaling; the code multiplies some entries by a float constant, probably `FracturedModLevelRequirementMultiplier`, not modelled), and that `-` subtracts. The attribute requirement function itself has no reader through an immediate for `local_strength_requirement_+` (data row 2213, exe index 2214; searched .text), so the attribute order stays choice 1.
6. **A global increase to requirements applies to every worn item** (equipment and gems, the text says); gems are not checked, so the skill half of the melee rules changes nothing.
7. **The effect of Socketed Augment items adds to the scale of each type** (with the type's own effect stat); the client gives no rule for combining them.

## Oracle

PoB 0.26.0 at 2e216b1 (test oracle only, `Pob2Engine`, not the MCP server): 17 rows, 17 agree: requirements of 8 item variants (`item.requirements`), Life per socket filled (0, 1, 2
runes), Chaos Resistance per corrupted item (1, 2, 3 items), attack speed increase and critical chance of an alternate-quality bow at quality 0, 5, 20.
`scripts/check_item_properties_pob.py`, `docs/evidence/item-properties/oracle-rows.json`.

## What remains

`global_equipment_attribute_requirements_+%` (the executable adds it for equipment; no item mod or passive node carries it), fractured-mod level scaling, gem requirements and gem quality, catalyst quality, weapon range (needs a consumer), the defence stats that
read the total requirements of armour (`armour_+_from_%_strength_requirements_...`), the unmet-Strength damage.
