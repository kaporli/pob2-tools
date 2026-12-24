"""Item properties read from the client (#352). Opt-in: the gear index only reads them when a `catalog.item_properties/1` snapshot is
attached (`GearIndex.itemprops`); without it nothing changes. /2 adds the class flags of every base
and the colour of every support gem.

What the client holds, and where:
* base attribute requirements: `AttributeRequirements` (base item, ReqStr, ReqInt, ReqDex), by `BaseItemTypes.Id`;
* the class flags of a base (`ItemClasses.ItemClassFlags`): 0 marks a martial weapon (the classes the MartialWeapon glossary text lists)
  and 2 a melee class; the executable's melee weapon test asks for both (0x2b56e70 with the mask 5);
* the stat texts (`stat_descriptions.csd`) of every stat this module reads. A stat that scales with the sockets filled or with the
  corrupted items worn is read from its own client text: the text ends with the count it scales with ("per Socket filled", "for each
  Corrupted Item [Equipped]", "if no [Equipped] Items are Corrupted", "if all [Equipped] items are Corrupted"), and the text before
  that ending is what one count gives. The ending is checked at capture (a changed text refuses the snapshot);
* the quality stats of the alternate weapon qualities ("per 4% Quality"): the number is read from the text.
What the client does not hold in a readable form: how requirements combine, how a fraction of quality rounds, what a stat with no
text does (`local_level_requirement_+`). Those are engine model choices (docs/specs/item-properties.md). Stats the client names that no
scoring path reads are in `REFUSED` with the reason.
"""
from __future__ import annotations

import copy
import re

from ..chayula.client import read_files, read_tables
from ..domain.identity import content_hash

SCHEMA = "catalog.item_properties/2"
SCHEMAS = ("catalog.item_properties/1", SCHEMA)  # /1 has no class flags: the rules of martial and melee weapons are then refused
MARTIAL, MELEE = 0, 2  # ItemClassFlags
TABLES = (("AttributeRequirements", ("BaseItemType", "ReqStr", "ReqInt", "ReqDex")), ("BaseItemTypes", ("Id", "DropLevel", "ItemClass")),
          ("ItemClasses", ("Id", "ItemClassFlags")), ("SkillGems", ("GemColour", "GemEffects")), ("GemEffects", ("GrantedEffect",)),
          ("GrantedEffects", ("Id", "IsSupport")), ("Mods", ("Id", "ImplicitTags")), ("Tags", ("Id",)))
RESIST_TAGS = {"fire": "fire_resistance", "cold": "cold_resistance", "lightning": "lightning_resistance"}  # Tags.Id of a mod
ATTRIBUTES = ("Str", "Dex", "Int")

# Text ending -> what the stat scales with. "sockets": runes and soul cores socketed in the item (the stat id says
# `rune_or_soul_core`, the text "Socket filled"); "corrupted": corrupted items worn; "none": no corrupted item worn; "all":
# every worn item corrupted.
ENDINGS = (
    (" per Socket filled", "sockets"),
    (" for each Corrupted Item [Equipped]", "corrupted"),
    (" per [Corrupted] Item [Equipped]", "corrupted"),
    (" if no [Equipped] Items are Corrupted", "none"),
    (" if all [Equipped] Items are Corrupted", "all"),
    (" if all [Equipped] items are Corrupted", "all"),
)
# The stats read this way (each one's text must end as `ENDINGS` says).
SCALED = {
    "local_base_maximum_life_+_per_rune_or_soul_core": "sockets",
    "local_maximum_life_+%_per_rune_or_soul_core": "sockets",
    "local_base_maximum_mana_+_per_rune_or_soul_core": "sockets",
    "local_maximum_mana_+%_per_rune_or_soul_core": "sockets",
    "local_base_chaos_damage_resistance_%_per_rune_or_soul_core": "sockets",
    "local_stun_threshold_+_per_rune_or_soul_core": "sockets",
    "local_spirit_+_per_rune_or_soul_core": "sockets",
    "local_all_attributes_+_per_rune_or_soul_core": "sockets",
    "local_all_attributes_+%_per_rune_or_soul_core": "sockets",
    "local_global_armour_evasion_energy_shield_+%_per_rune_or_soul_core": "sockets",
    "local_item_found_rarity_+%_per_rune_or_soul_core": "sockets",
    "local_resist_all_elements_+%_per_rune_or_soul_core": "sockets",
    "local_base_life_regeneration_rate_per_minute_+_per_rune_or_soul_core": "sockets",
    "local_base_self_critical_strike_multiplier_-%_per_rune_or_soul_core": "sockets",
    "all_resistances_%_per_equipped_corrupted_item": "corrupted",
    "base_chaos_damage_resistance_%_per_equipped_corrupted_item": "corrupted",
    "maximum_life_+%_per_equipped_corrupted_item": "corrupted",
    "chaos_damage_+%_per_equipped_corrupted_item": "corrupted",
    "skill_speed_+%_per_equipped_corrupted_item": "corrupted",
    "spirit_+%_per_equipped_corrupted_item": "corrupted",
    "maximum_divinity_+%_per_equipped_corrupted_item": "corrupted",
    "life_+%_with_no_corrupted_equipped_items": "none",
    "life_regeneration_per_minute_with_no_corrupted_equipped_items": "none",
    "energy_shield_recharge_rate_per_minute_with_all_corrupted_equipped_items": "all",
    "mana_recharge_rate_per_minute_with_all_corrupted_equipped_items": "all",
}
# Stats whose stripped text the lexicon would read as something else than the client says: refused, not scaled.
MISREAD = {
    "local_base_self_critical_strike_multiplier_-%_per_rune_or_soul_core":
        "the text says hits against you; the stat lexicon reads the stripped text as the player's own critical bonus",
}
# Alternate weapon quality: stat -> the local weapon stat it adds `value` of per N percent of quality (N is read from the text).
QUALITY_LOCAL = {"local_critical_strike_chance_+%_per_4%_quality": "local_critical_strike_chance_+%",
                 "local_attack_speed_+%_per_8%_quality": "local_attack_speed_+%"}
QUALITY_NO_TARGET = {
    "local_accuracy_rating_+%_per_2%_quality": "the weapon block holds flat accuracy only: no local increased accuracy is read",
    "local_elemental_damage_+%_per_2%_quality": "the weapon block holds physical and added damage only: no local increased elemental damage is read",
    "local_area_of_effect_+%_per_4%_quality": "an area of effect from the weapon's quality is a local-to-attack increase the hit rows do not read",
    "local_weapon_range_+_per_10%_quality": "nothing in the scorer depends on weapon range (see local_weapon_range_+)",
}
NO_DAMAGE, NO_DEFENCES = "local_quality_does_not_increase_damage", "local_quality_does_not_increase_defences"
SOCKETED_EFFECT = "local_socketed_items_effect_+%"  # "increased effect of Socketed [Augment] Items"

# Stats that let the item's Soul Cores (no other type) also count as in another item class.
SOUL_CORE_ALSO = {"local_soul_core_gain_benefits_from_helmet_as_well": "Helmet", "local_soul_core_gain_benefits_from_gloves_as_well": "Gloves",
                  "local_soul_core_gain_benefits_from_boots_as_well": "Boots", "local_soul_core_gain_benefits_from_sceptre_as_well": "Sceptre"}

# Requirements: the stats that change an item's attribute requirements.
REQ_ADD = {"local_strength_requirement_+": ("Str",), "local_dexterity_requirement_+": ("Dex",),
           "local_intelligence_requirement_+": ("Int",), "local_strength_and_intelligence_requirement_+": ("Str", "Int")}
REQ_INC = {"local_strength_requirement_+%": ("Str",), "local_dexterity_requirement_+%": ("Dex",),
           "local_intelligence_requirement_+%": ("Int",), "local_attribute_requirements_+%": ATTRIBUTES}
REQ_CONVERT = {"local_requirements_%_to_convert_to_strength": "Str", "local_requirements_%_to_convert_to_dexterity": "Dex",
               "local_requirements_%_to_convert_to_intelligence": "Int"}
REQ_NONE = "local_no_attribute_requirements"
REQ_GLOBAL_INC = "global_item_attribute_requirements_+%"          # equipment and skill gems
REQ_GLOBAL_WEAPON_INC = "global_weapon_attribute_requirements_+%"  # martial weapons
REQ_GLOBAL_NONE = "global_equipment_no_attribute_requirements"
REQ_IGNORE_GLOVES = "ignore_attribute_requirements_for_gloves"
REQ_IGNORE_MAIN_STR = "ignore_strength_requirements_of_weapons_equipped_in_main_hand"
# Rules of melee weapons (the executable's requirement check, 0x210c9d0): Strength ignored, or every other attribute also met by the named one.
# The skill gem half of the texts is not read: the scorer checks no gem requirement.
REQ_IGNORE_MELEE_STR = "ignore_strength_requirements_of_melee_weapons_and_skills"
REQ_SATISFY = {"strength_can_satisfy_dexterity_and_intelligence_requirements_of_melee_weapons_and_skills": "Str",
               "dexterity_can_satisfy_strength_and_intelligence_requirements_of_melee_weapons_and_skills": "Dex"}
REQ_GIANTS_BLOOD, REQ_GIANTS_BLOOD_FACTOR = "keystone_giants_blood", 3  # martial weapons ask three times as much (executable 0x29186a0)
KEYSTONES = {REQ_GIANTS_BLOOD}  # the requirement check reads one effect of it, the keystones model the others (half the Life of Strength)
REQ_CLASS_RULES = {REQ_GLOBAL_WEAPON_INC, REQ_IGNORE_MELEE_STR, REQ_GIANTS_BLOOD, *REQ_SATISFY}  # need the class flags of the base
# Level requirement stats (read by the requirement check): `+` adds, `-` is a reduction (text "{0:+d} reduced Level Requirement"), the override sets it.
LEVEL_ADD, LEVEL_REDUCE, LEVEL_OVERRIDE = "local_level_requirement_+", "local_level_requirement_-", "local_level_requirement_override"
# Stats the check reads that give no requirement of their own: `take_physical_...` is the damage taken for unmet Strength, which is zero because an unmet
# requirement already refuses the build; Tabula Rasa's stat (no client text) is read from its id as no requirement (model choice).
REQ_ZERO = "take_physical_damage_equal_to_%_total_unmet_strength_requirements_on_attack"
REQ_TABULA = "local_unique_tabula_rasa_no_requirement_or_energy_shield"
REQ_STATS = (set(REQ_ADD) | set(REQ_INC) | set(REQ_CONVERT)
             | {REQ_NONE, REQ_GLOBAL_INC, REQ_GLOBAL_WEAPON_INC, REQ_GLOBAL_NONE, REQ_IGNORE_GLOVES, REQ_IGNORE_MAIN_STR, *REQ_CLASS_RULES,
                LEVEL_ADD, LEVEL_REDUCE, LEVEL_OVERRIDE, REQ_ZERO, REQ_TABULA})

# Stats the client names that no scoring path of the scorer reads, with the reason.
REFUSED = {
    "local_weapon_range_+": "nothing in the scorer depends on weapon range: no damage, defence or survival number uses the reach of a skill",
    "local_has_no_sockets": "an item with no sockets takes no cores; the item's own `sockets` count is checked against the class maximum",
    "local_one_socket_each_colour_only": "sockets have no colour in this client's core tables (SoulCores carry no socket colour)",
    "local_item_allow_modification_while_corrupted": "crafting: it changes what can be done to the item, not what the worn item does",
    "local_force_corruption_outcome_two_enchants": "crafting: it changes the outcome of corrupting an item, not the worn item",
    "weapon_swap_speed_+%": "the score holds one weapon set: how fast the sets swap changes no number",
    "item_can_have_catalyst_quality_in_addition_to_base_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_life_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_mana_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_defense_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_physical_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_fire_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_cold_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_lightning_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_chaos_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_attack_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_caster_quality": "catalyst quality is not modeled: an item's quality is one number",
    "jewellery_speed_quality": "catalyst quality is not modeled: an item's quality is one number",
    "local_socketed_augments_have_no_effect": "the only mod carrying it is marked UNUSED in its id",
    "all_skill_gem_quality_+": "gem quality is not modeled: a skill gem's quality effect has no reader",
    "supported_active_skill_gem_quality_%": "gem quality is not modeled: a skill gem's quality effect has no reader",
    "corrupted_gem_experience_gain_+%": "gems are not levelled in the score",
    "local_soul_core_gain_benefits_from_shield_as_well": "the client names no one item class for this (a shield is several classes)",
    "local_can_only_socket_runes": "which augments an item takes is checked by `catalog.socketables`, not by this stat",
    "local_can_only_socket_soul_cores": "which augments an item takes is checked by `catalog.socketables`, not by this stat",
}
for _g in ("active_skill", "aura", "curse", "elemental", "herald", "movement", "non_vaal", "strength", "support", "vaal"):
    REFUSED[f"local_socketed_{_g}_gem_level_+"] = "the build's gems are not socketed in items (`Build.supports` belong to the skill): no gem to level"
del _g

VOCAB = tuple(sorted(set(SCALED) | set(QUALITY_LOCAL) | set(QUALITY_NO_TARGET) | {NO_DAMAGE, NO_DEFENCES, SOCKETED_EFFECT}
                     | set(REFUSED) | set(SOUL_CORE_ALSO) | REQ_STATS))


def ending_of(text):
    """(stripped text, scale kind) of a stat text, or None."""
    for suffix, kind in ENDINGS:
        if text.endswith(suffix):
            return text[:-len(suffix)], kind
    return None


def _first_text(entry):
    variants = (entry or {}).get("variants") or []
    return variants[0]["text"] if variants else None


def quality_step(entry):
    """N of "per N% Quality" from the first text of a quality stat."""
    m = re.search(r"per (\d+)% Quality", _first_text(entry) or "")
    if not m:
        raise ValueError("text has no 'per N% Quality'")
    return int(m.group(1))


def check_texts(stat_text, strict=True):
    """Raise ValueError unless every scaled stat's text ends as it says and every quality stat names its step. `strict` False
    skips the stats the text table does not hold (the coverage map reads only the stats that occur on a mod or a node)."""
    for stat, kind in SCALED.items():
        if not strict and stat not in stat_text:
            continue
        item = stat_text.get(stat)
        text = _first_text(item["entry"]) if isinstance(item, dict) else None
        found = ending_of(text) if text else None
        if found is None or found[1] != kind:
            raise ValueError(f"{stat}: the client text no longer ends with the count it scales with")
    for stat in list(QUALITY_LOCAL) + list(QUALITY_NO_TARGET):
        if not strict and stat not in stat_text:
            continue
        item = stat_text.get(stat)
        if not isinstance(item, dict):
            raise ValueError(f"{stat}: no client text")
        quality_step(item["entry"])


def capture(install, tools):
    from . import client_stats
    build, versions, digest, raw = read_files(install, tools, (), TABLES)
    t = raw["tables"]
    names = [r["Id"] for r in t["BaseItemTypes"]]
    req = {}
    for r in t["AttributeRequirements"]:
        base = names[r["BaseItemType"]]
        if base in req:
            raise ValueError(f"duplicate attribute requirements for {base}")
        req[base] = [r["ReqStr"], r["ReqDex"], r["ReqInt"]]
    jewellery = ("/Rings/", "/Amulets/", "/Belts/")
    levels = {r["Id"]: r["DropLevel"] for r in t["BaseItemTypes"] if r["Id"] in req or any(j in r["Id"] for j in jewellery)}
    classes = t["ItemClasses"]
    flags = {r["Id"]: sorted(classes[r["ItemClass"]]["ItemClassFlags"] or []) for r in t["BaseItemTypes"] if r["Id"] in levels}
    colours = {}
    for gem in t["SkillGems"]:
        for e in gem["GemEffects"] or []:
            granted = t["GemEffects"][e]["GrantedEffect"]
            if granted is not None and t["GrantedEffects"][granted]["IsSupport"]:
                colours[t["GrantedEffects"][granted]["Id"]] = gem["GemColour"]
    tags = [r["Id"] for r in t["Tags"]]
    if not set(RESIST_TAGS.values()) <= set(tags):
        raise ValueError("a resistance tag is missing from the client")
    tagged = [(r["Id"], {tags[i] for i in r["ImplicitTags"] or []}) for r in t["Mods"]]
    resist = {e: sorted(m for m, held in tagged if tag in held) for e, tag in RESIST_TAGS.items()}
    wide = read_tables(install, tools, stats=True)[3]
    data = client_stats.project(wide)
    stat_text = {}
    for s in VOCAB:
        if s in data["stats"]:
            keys = ("Id", "IsLocal", "IsWeaponLocal", "Semantic")
            stat_text[s] = {"row": {k: data["stats"][s][k] for k in keys}, "entry": data["text"].get(s)}
    missing = [s for s in VOCAB if s not in data["stats"]]
    if missing:
        raise ValueError("stats missing from the client: " + ", ".join(missing))
    check_texts(stat_text)
    return {"schema": SCHEMA, "requirements": dict(sorted(req.items())), "drop_levels": dict(sorted(levels.items())),
            "class_flags": dict(sorted(flags.items())), "gem_colours": dict(sorted(colours.items())), "resist_mods": resist,
            "stat_text": stat_text,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest, "files": raw["files"],
                        "bundles": raw["bundles"]}}


class ItemProperties:
    """A validated snapshot. `scaled[stat]` is (kind, lexicon result of the text before the count); `quality[stat]` is
    (step, local stat); `requirements` is {base id: (str, dex, int)}."""

    def __init__(self, body, strict=True):
        self.body = body
        self.requirements = {k: tuple(v) for k, v in body["requirements"].items()}
        self.drop_levels = dict(body.get("drop_levels", {}))
        self.class_flags = {k: frozenset(v) for k, v in body["class_flags"].items()} if "class_flags" in body else None
        self.gem_colours = dict(body["gem_colours"]) if "gem_colours" in body else None
        self.resist_mods = {e: frozenset(body.get("resist_mods", {}).get(e, ())) for e in RESIST_TAGS}
        text = body["stat_text"]
        check_texts(text, strict)
        from . import client_stats
        lex = client_stats.lexicon(2)
        self.scaled = {}
        for stat, kind in SCALED.items():
            if stat in MISREAD or stat not in text:
                continue
            item = text[stat]
            entry = copy.deepcopy(item["entry"])
            for v in entry["variants"]:
                found = ending_of(v["text"])
                if found is None:
                    raise ValueError(f"{stat}: a text variant does not end with the count")
                v["text"] = found[0]
            row = dict(item["row"])
            row["IsLocal"] = False  # the stripped text is a global effect of the item's wearer
            self.scaled[stat] = (kind, client_stats.derive(stat, row, entry, lex))
        self.quality = {s: (quality_step(text[s]["entry"]), t) for s, t in QUALITY_LOCAL.items() if s in text}
        self.vocab = frozenset(body["stat_text"])

    def reason(self, stat):
        """Why a stat of the vocabulary is not applied, or None when it is read."""
        if stat in MISREAD:
            return MISREAD[stat]
        if stat in SCALED:
            result = self.scaled[stat][1]
            return None if result["templates"] else result["reason"]
        if stat in QUALITY_NO_TARGET:
            return QUALITY_NO_TARGET[stat]
        if stat in REFUSED:
            return REFUSED[stat]
        return None

    def count(self, kind, item, worn, soc):
        """Multiplier of a scaled stat on `item` among the worn items. Raises ValueError when the sockets cannot be counted."""
        if kind == "sockets":
            cores = list(item.get("soul_cores", ()))
            if not cores:
                return 0
            if soc is None:
                raise ValueError("socketed cores need a catalog.socketables snapshot to be counted")
            return sum(1 for c in cores if c in soc.cores and soc.cores[c]["type"] in ("Rune", "SoulCore"))
        corrupted = sum(1 for it in worn if it.get("corrupted"))
        if kind == "corrupted":
            return corrupted
        if kind == "none":
            return 1 if corrupted == 0 else 0
        return 1 if worn and corrupted == len(worn) else 0  # "all"

    def quality_value(self, stat, value, quality):
        """Local stat and amount of an alternate quality stat at `quality` percent: floor(value x quality / step)."""
        step, local = self.quality[stat]
        return local, (value * quality) // step


READER = "item properties (opt-in, catalog.item_properties)"
# Stats other opt-in readers already consume (catalog.socketables, catalog.item_quality), claimed here for the coverage map.
SOCKET_STATS = ("local_item_max_sockets_+", "local_has_X_sockets", "local_item_benefit_socketable_as_if_helmet",
                "local_item_benefit_socketable_as_if_gloves", "local_item_benefit_socketable_as_if_boots",
                "local_item_benefit_socketable_as_if_body_armour", "local_item_benefit_socketable_as_if_shield",
                "local_rune_effect_+%", "local_soul_core_effect_+%", "local_non_fox_idols_gain_additional_socketable_mods")
QUALITY_STATS = ("local_maximum_quality_+", "local_maximum_quality_is_%")


def claims(stat_text):
    """{stat id: (status, reader, reason)} of the vocabulary and of the stats `catalog.socketables` and `catalog.item_quality` read,
    for the coverage map. A stat is `modeled` only when a scorer path consumes it: its rows are applied by a consumer, it sets a local
    weapon stat, it is read by the requirement check or the quality limit, or by the socketed items. `stat_text` is {stat: {"row", "entry"}}."""
    props = ItemProperties({"requirements": {}, "stat_text": {s: v for s, v in stat_text.items() if s in VOCAB}}, strict=False)
    out = {}
    for stat in VOCAB:
        if stat in SCALED:
            reason = props.reason(stat) if stat in stat_text else None
            if stat not in stat_text:
                continue
            if reason is None:
                from . import client_stats
                rows = client_stats.rows(stat, 1, "item", props.scaled[stat][1])
                bad = next((r["unapplied"] for r in rows if "unapplied" in r), None)
                reason = bad
            out[stat] = ("modeled", READER, "") if reason is None else ("missing", "", reason)
        elif stat in QUALITY_LOCAL:
            out[stat] = ("modeled", READER, "")
        elif stat in QUALITY_NO_TARGET or stat in REFUSED:
            out[stat] = ("missing", "", props.reason(stat))
        else:  # requirements, the effect of socketed items, quality that does not increase damage or defences
            out[stat] = ("modeled", READER, "")
    for stat in SOCKET_STATS:
        out[stat] = ("modeled", "catalog.socketables (opt-in)", "")
    for stat in QUALITY_STATS:
        out[stat] = ("modeled", "catalog.item_quality (opt-in)", "")
    return out


def load(snapshot, digest):
    if (not isinstance(snapshot, dict) or snapshot.get("schema") not in SCHEMAS or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("requirements"), dict) or not isinstance(snapshot.get("drop_levels"), dict) or not isinstance(snapshot.get("stat_text"), dict)
            or (snapshot["schema"] == SCHEMA and not all(isinstance(snapshot.get(k), dict) for k in ("class_flags", "gem_colours", "resist_mods")))):
        raise ValueError("invalid or stale item properties snapshot")
    return ItemProperties(snapshot)


def main():
    import argparse
    import json
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    snap = capture(args.install.resolve(), args.tools.resolve())
    if args.out:
        args.out.write_text(json.dumps(snap, indent=1, sort_keys=True) + "\n", encoding="utf-8", newline="\n")
    print(snap["sources"]["steam_build"], len(snap["requirements"]), len(snap["stat_text"]), content_hash(snap))


if __name__ == "__main__":
    main()
