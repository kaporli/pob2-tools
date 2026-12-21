# Item properties (#352, opt-in)

Parent #80, #23; the "item properties" package of the coverage map (#324). With `hashes={"item_properties": H}` in `from_client` the gear index
gains `GearIndex.itemprops` (`catalog.item_properties/1`) and the scorer reads the item properties below. Without it nothing changes: `score()` and
every pinned digest are as before. Rule id suffix `+item-properties`. Evidence: `docs/evidence/item-properties/`. Spec of the item layer: `docs/specs/gear.md`.

## What is client data

| Item | Source |
|---|---|
| Base attribute requirements (Strength, Dexterity, Intelligence) of every armour and weapon base | `AttributeRequirements` by `BaseItemTypes.Id` (1788 rows; jewellery has none) |
| An item can be worn only when the character meets its requirements | KeywordPopups `Attributes` ("meet requirements to use Equipment and Gems"); `MtxEquipErrorLackingStats` "Stat requirements not met" |
| What a requirement stat does | stat text of `local_{strength,dexterity,intelligence}_requirement_+` (and `+%`), `local_strength_and_intelligence_requirement_+`, `local_attribute_requirements_+%`, `local_requirements_%_to_convert_to_*`, `local_no_attribute_requirements`, `global_item_attribute_requirements_+%`, `global_equipment_no_attribute_requirements`, `ignore_attribute_requirements_for_gloves`, `ignore_strength_requirements_of_weapons_equipped_in_main_hand` |
| A stat per Socket filled, per Corrupted Item Equipped, if no or if all Equipped Items are Corrupted | the stat's own text: it ends with the count it scales with, and the text before that is what one count gives. The ending is checked at capture, so a changed text refuses the snapshot. The effect of one count is read by the stat lexicon from the stripped text, like any other stat |
| Which sockets count: runes and soul cores | the stat id (`per_rune_or_soul_core`); the text says "Socket filled". `SoulCoreTypes` has `Rune` and `SoulCore` apart from `Idol`, `AbyssalEye`, `CongealedMist` |
| Alternate weapon quality: N from "per N% Quality"; "Quality does not increase Damage / Defences" | stat text (`local_critical_strike_chance_+%_per_4%_quality`, `local_attack_speed_+%_per_8%_quality`, `local_quality_does_not_increase_damage`, `local_quality_does_not_increase_defences`) |
| The effect of Socketed Augment items | stat text of `local_socketed_items_effect_+%` |

Stats other opt-in readers already consume are claimed in the map: `catalog.socketables` (`local_item_max_sockets_+`, `local_has_X_sockets`, the five
`local_item_benefit_socketable_as_if_*`, `local_rune_effect_+%`, `local_soul_core_effect_+%`, the idol unlock) and `catalog.item_quality`
(`local_maximum_quality_+`, `local_maximum_quality_is_%`).

## Engine rules

* **Requirements** (`combat/item_requirements.py`, in `ClientScorer._score_one` after the defences are known). Per item: base (client table), then the
  conversion stats (a share of each other attribute's base moves to the target), then the flat additions, then the sum of the item's and the global
  increases, rounded down. `local_no_attribute_requirements`, `global_equipment_no_attribute_requirements` and the gloves ignore stat give zero. A
  worn armour or weapon base missing from the table refuses (jewellery has no row and asks nothing). The character's attributes are those of the
  defence model (`defences()["attributes"]`). Any unmet requirement refuses the build with the slot, attribute, need and have. Requirement rules the
  engine does not evaluate (`REQ_UNJUDGED`: melee-only ignore, "can satisfy", level requirements, Tabula Rasa, `global_weapon_attribute_requirements_+%`)
  refuse the build with a reason instead of judging it.
* **Per Socket filled** (`catalog/gear.py`): the rows of the stripped text, with the value multiplied by the runes and soul cores socketed in the item.
  Idols and other types do not count. Without a socketables snapshot, an item with cores refuses these stats.
* **Per corrupted item**: the same with the number of worn items with `"corrupted": true`; "if no" and "if all" are one or zero.
* **Alternate quality**: the local weapon stat `floor(value x quality / N)` (crit chance increase, attack speed increase). The quality stat that does not increase damage
  or defences gives zero quality of that kind in `item_quality.limit` (the weapon's physical multiplier, the armour's defence multiplier).
* **Effect of socketed items** adds to the scale of every core type of the item.

## Refused, with the client reason

`catalog.item_properties.REFUSED`, `QUALITY_NO_TARGET`, `MISREAD`, `REQ_UNJUDGED` carry each reason; the coverage map shows it. In short: weapon range (no
scorer number uses reach; `local_weapon_range_+` and the per-quality range); socketed gem levels (the build's gems are not socketed in items);
catalyst and gem quality; weapon swap speed; the crafting-only stats (`local_item_allow_modification_while_corrupted`, forced corruption outcomes);
accuracy, elemental damage and area per quality (the weapon block has no field for them); `local_resist_all_elements_+%_per_...` and the per-socket
life regeneration (the lexicon grammar does not read the stripped text); the per-socket reduced critical bonus (the text is about hits against you and the lexicon
would read the player's own); all resistances and Divinity per corrupted item and rarity per socket (rows are produced, no consumer reads them).

Mis-filed in this package by the family regex (their text says trigger, corrupted blood, body armour, stone skin, warcry): `generic_ongoing_trigger_*` (47 units),
`*_corrupted_blood*`, `body_armour_grants_*`, `stone_skin_*`, the warcry stats. They belong to other packages and are untouched.

## Model choices (#135)

Not client values; each is a choice of the engine:

1. **How requirements combine.** The client gives the base table and the stat texts, not the order. The engine converts, adds, multiplies by the
   increases and rounds down. PoB 0.26.0 does the same; 8 of 8 requirement rows agree.
2. **Quality in steps.** "per 4% Quality" is read as `floor(value x quality / 4)`, not as whole steps of 4. The client does not say; PoB does the same for crit and attack speed.
3. **Idols do not count as filled sockets.** The stat id names runes and soul cores; the text says "Socket filled".
4. **An unmet requirement refuses the build** instead of removing the item. The client says the item cannot be worn, not what the score of a build with it should be.
5. **Level requirements are not judged.** The client holds no rule and no text for `local_level_requirement_+` or the override. Searched: the dump (`client_dump.py search`: the two mods that use it, the stat description files) and the executable (strings: only `no_level_requirement` and `FracturedModLevelRequirementMultiplier`, neither a combination rule).
6. **A global increase to requirements applies to every worn item** (equipment and gems, the text says); gems are not checked.
7. **The effect of Socketed Augment items adds to the scale of each type** (with the type's own effect stat); the client gives no rule for combining them.

## Oracle

PoB 0.26.0 at 2e216b1 (test oracle only, `Pob2Engine`, not the MCP server): 17 rows, 17 agree: requirements of 8 item variants (`item.requirements`), Life per socket filled (0, 1, 2
runes), Chaos Resistance per corrupted item (1, 2, 3 items), attack speed increase and critical chance of an alternate-quality bow at quality 0, 5, 20.
`scripts/check_item_properties_pob.py`, `docs/evidence/item-properties/oracle-rows.json`.

## What remains

Level requirements, requirement rules in `REQ_UNJUDGED`, gem requirements and gem quality, catalyst quality, weapon range (needs a consumer), the defence stats that
read the total requirements of armour (`armour_+_from_%_strength_requirements_...`), the unmet-Strength damage, per-colour sockets.
