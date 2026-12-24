"""Attribute requirements of worn items against the character's attributes (#352, opt-in with `catalog.item_properties`).

The client holds the base requirements of every armour and weapon (`AttributeRequirements`) and the text of the stats that change them.
How an item's own stats combine is an engine model choice (docs/specs/item-properties.md); how the global ones do is the executable's.

  base (client table), then `local_requirements_%_to_convert_to_*` (a share of each other attribute's base moves to the target),
  then the item's flat additions, then the item's increases, rounded down;
  then the global increases (0x29186a0): "increased Attribute Requirements" plus, for a martial weapon, the Martial Weapons one, in one sum,
  times 3 for a martial weapon with Giant's Blood, rounded to the nearest whole number, at least 0.

The check (0x210c9d0) compares each attribute with its own requirement. On a melee weapon Strength may be ignored, or Strength (Dexterity)
also meets the requirement of either other attribute when it is as high as that requirement.

Level requirement (settled by the executable, see docs/specs/item-properties.md): if `local_level_requirement_override` is non-zero the requirement
is its value (at least 0); otherwise the larger of the base item's `DropLevel` and 4/5 of the highest level of the item's mods (rounded down), plus
`local_level_requirement_+` minus `local_level_requirement_-`, at least 0. Which mods count, and DropLevel as the base term, are engine model choices.

A requirement the character does not meet makes the item unwearable (client text, KeywordPopups Attributes: attributes are used "to meet
requirements to use Equipment"); the score refuses the build and names the item, the attribute and the shortfall.
"""
from __future__ import annotations

import math
from fractions import Fraction

from ..catalog import item_properties as ip
from .spirit import f32

JEWELLERY_SLOTS = ("Amulet", "Ring 1", "Ring 2", "Belt")


def item_stats(item, gear, soc):
    """[(stat id, value)] of the worn mods of an item and of the stats its socketed cores give."""
    out = []
    for mod in item.get("mods", ()):
        entry = gear[mod["mod_id"]] if mod.get("mod_id") in gear else None
        if entry is not None:
            out += [(sid, v) for (sid, _), v in zip(entry["stats"], mod["values"])]
    cores = list(item.get("soul_cores", ()))
    if cores and soc is not None and item.get("base_id") in soc.bases:
        classes = [soc.bases[item["base_id"]]]
        for core in cores:
            if core in soc.cores:
                for row in soc.rows_for(core, classes):
                    out += [(s, v) for s, v in row["stats"]]
    return out


def requirements(props, gear, soc, item, global_stats):
    """{"Str": n, "Dex": n, "Int": n} an item asks for, before an attribute meets the requirement of another (`unmet`). `global_stats` is [(stat id, value)] of the allocated nodes and every worn item.
    Raises ValueError for a base the client table does not list (an armour or weapon) or a rule the engine does not evaluate."""
    slot, base = item["slot"], item["base_id"]
    found = props.requirements.get(base)
    if found is None:
        if slot not in JEWELLERY_SLOTS:
            raise ValueError(f"item:{slot}: {base} has no attribute requirements row in the client")
        found = (0, 0, 0)
    stats = item_stats(item, gear, soc)
    gl = list(global_stats)
    martial, melee = _weapon(props, slot, base, gl)
    if (any(s in (ip.REQ_NONE, ip.REQ_TABULA) and v for s, v in stats) or any(s == ip.REQ_GLOBAL_NONE and v for s, v in gl)
            or (slot == "Gloves" and any(s == ip.REQ_IGNORE_GLOVES and v for s, v in gl))):
        return {a: 0 for a in ip.ATTRIBUTES}
    base = dict(zip(("Str", "Dex", "Int"), found))
    conv = {a: Fraction(sum(v for s, v in stats if ip.REQ_CONVERT.get(s) == a), 100) for a in ip.ATTRIBUTES}
    if any(conv.values()):
        total = sum(base.values())
        moved = {a: conv[a] * (total - base[a]) + base[a] * (1 - sum(conv[b] for b in ip.ATTRIBUTES if b != a)) - base[a]
                 for a in ip.ATTRIBUTES}
        base = {a: base[a] + moved[a] for a in ip.ATTRIBUTES}
    giants = ip.REQ_GIANTS_BLOOD_FACTOR if martial and any(s == ip.REQ_GIANTS_BLOOD and v for s, v in gl) else 1
    out = {}
    for a in ip.ATTRIBUTES:
        flat = sum(v for s, v in stats if a in ip.REQ_ADD.get(s, ()))
        inc = sum(v for s, v in stats if a in ip.REQ_INC.get(s, ()))
        own = max(0, ((Fraction(base[a]) + flat) * (100 + inc) / 100).__floor__())
        worn = sum(v for s, v in gl if s == ip.REQ_GLOBAL_INC or (martial and s == ip.REQ_GLOBAL_WEAPON_INC))
        scaled = f32(f32(f32(f32(100 + worn) / 100) * own) * giants)  # 0x29186a0 multiplies single precision floats in this order
        out[a] = max(0, math.floor(f32(scaled + 0.5)))  # 0x65fcc0
    if slot == "Weapon 1" and any(s == ip.REQ_IGNORE_MAIN_STR and v for s, v in gl):
        out["Str"] = 0
    if melee and any(s == ip.REQ_IGNORE_MELEE_STR and v for s, v in gl):
        out["Str"] = 0
    return out


def _weapon(props, slot, base, global_stats):
    """(martial weapon, melee weapon) of a base, from its class flags. A snapshot without the flags refuses a build whose stats need them."""
    if props.class_flags is None:
        need = next((s for s, v in global_stats if s in ip.REQ_CLASS_RULES and v), None)
        if need and slot not in JEWELLERY_SLOTS:
            raise ValueError(f"item:{slot}: {need} needs the class flags of a catalog.item_properties/2 snapshot")
        return False, False
    flags = props.class_flags.get(base, frozenset())
    return ip.MARTIAL in flags, {ip.MARTIAL, ip.MELEE} <= flags


def level_requirement(props, gear, item):
    """The level an item asks for: the executable's rule (override, else max(DropLevel, 4/5 of the highest mod level), plus the level stats)."""
    base = item["base_id"]
    if base not in props.drop_levels:
        raise ValueError(f"item:{item['slot']}: {base} has no DropLevel in the client")
    stats, top = [], 0
    for mod in item.get("mods", ()):
        entry = gear[mod["mod_id"]] if mod.get("mod_id") in gear else None
        if entry is not None:
            stats += [(sid, v) for (sid, _), v in zip(entry["stats"], mod["values"])]
            top = max(top, entry["level"])
    override = sum(v for s, v in stats if s == ip.LEVEL_OVERRIDE)
    if override:
        return max(0, override)
    shift = sum(v for s, v in stats if s == ip.LEVEL_ADD) - sum(v for s, v in stats if s == ip.LEVEL_REDUCE)
    return max(0, max(props.drop_levels[base], top * 4 // 5) + shift)


def unmet(props, gear, soc, items, global_stats, attributes, level=None, unknown=None):
    """[{"slot", "attribute", "needs", "has"}] of every requirement of a worn item that the attributes do not meet, and the
    requirements of each item as {slot: {attribute: n}}. unknown: a list that takes the reason for an item whose base the client tables do not
    list; without it such an item raises."""
    asked, short = {}, []
    satisfy = {ip.REQ_SATISFY[s] for s, v in global_stats if s in ip.REQ_SATISFY and v}
    for item in items:
        missing = [why for why, table in (("attribute requirements row", props.requirements if item["slot"] not in JEWELLERY_SLOTS else None),
                                          ("DropLevel", props.drop_levels if level is not None else None))
                   if table is not None and item["base_id"] not in table]
        if missing and unknown is not None:
            unknown.append(f"item:{item['slot']}: {item['base_id']} has no {missing[0]} in the client, its requirements are not checked")
            continue
        need = requirements(props, gear, soc, item, global_stats)
        if level is not None:
            need["Level"] = level_requirement(props, gear, item)
            if need["Level"] > level:
                short.append({"slot": item["slot"], "attribute": "Level", "needs": need["Level"], "has": level})
        asked[item["slot"]] = need
        melee = _weapon(props, item["slot"], item["base_id"], global_stats)[1]
        for a in ip.ATTRIBUTES:
            has = max([attributes[a]] + [attributes[b] for b in satisfy if melee])
            if need[a] > has:
                short.append({"slot": item["slot"], "attribute": a, "needs": need[a], "has": has})
    return short, asked
