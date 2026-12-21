"""Attribute requirements of worn items against the character's attributes (#352, opt-in with `catalog.item_properties`).

The client holds the base requirements of every armour and weapon (`AttributeRequirements`) and the text of the stats that change them.
It does not state how they combine: the order below is an engine model choice (docs/specs/item-properties.md).

  base (client table), then `local_requirements_%_to_convert_to_*` (a share of each other attribute's base moves to the target),
  then the item's flat additions, then the sum of the item's and the global increases, rounded down.

A requirement the character does not meet makes the item unwearable (client text, KeywordPopups Attributes: attributes are used "to meet
requirements to use Equipment"); the score refuses the build and names the item, the attribute and the shortfall.
"""
from __future__ import annotations

from fractions import Fraction

from ..catalog import item_properties as ip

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
    """{"Str": n, "Dex": n, "Int": n} an item asks for. `global_stats` is [(stat id, value)] of the allocated nodes and every worn item.
    Raises ValueError for a base the client table does not list (an armour or weapon) or a rule the engine does not evaluate."""
    slot, base = item["slot"], item["base_id"]
    found = props.requirements.get(base)
    if found is None:
        if slot not in JEWELLERY_SLOTS:
            raise ValueError(f"item:{slot}: {base} has no attribute requirements row in the client")
        found = (0, 0, 0)
    stats = item_stats(item, gear, soc)
    for sid, _ in stats + list(global_stats):
        if sid in ip.REQ_UNJUDGED or sid == ip.REQ_GLOBAL_WEAPON_INC:
            raise ValueError(f"item:{slot}: {sid} is not evaluated ({ip.REQ_UNJUDGED.get(sid, 'it applies to martial weapons, a class group the engine does not resolve here')})")
    gl = list(global_stats)
    if (any(s == ip.REQ_NONE and v for s, v in stats) or any(s == ip.REQ_GLOBAL_NONE and v for s, v in gl)
            or (slot == "Gloves" and any(s == ip.REQ_IGNORE_GLOVES and v for s, v in gl))):
        return {a: 0 for a in ip.ATTRIBUTES}
    base = dict(zip(("Str", "Dex", "Int"), found))
    conv = {a: Fraction(sum(v for s, v in stats if ip.REQ_CONVERT.get(s) == a), 100) for a in ip.ATTRIBUTES}
    if any(conv.values()):
        total = sum(base.values())
        moved = {a: conv[a] * (total - base[a]) + base[a] * (1 - sum(conv[b] for b in ip.ATTRIBUTES if b != a)) - base[a]
                 for a in ip.ATTRIBUTES}
        base = {a: base[a] + moved[a] for a in ip.ATTRIBUTES}
    out = {}
    for a in ip.ATTRIBUTES:
        flat = sum(v for s, v in stats if a in ip.REQ_ADD.get(s, ()))
        inc = (sum(v for s, v in stats if a in ip.REQ_INC.get(s, ()))
               + sum(v for s, v in gl if s == ip.REQ_GLOBAL_INC))
        value = (Fraction(base[a]) + flat) * (100 + inc) / 100
        out[a] = max(0, value.__floor__())
    if slot == "Weapon 1" and any(s == ip.REQ_IGNORE_MAIN_STR and v for s, v in gl):
        out["Str"] = 0
    return out


def unmet(props, gear, soc, items, global_stats, attributes):
    """[{"slot", "attribute", "needs", "has"}] of every requirement of a worn item that the attributes do not meet, and the
    requirements of each item as {slot: {attribute: n}}."""
    asked, short = {}, []
    for item in items:
        need = requirements(props, gear, soc, item, global_stats)
        asked[item["slot"]] = need
        for a in ip.ATTRIBUTES:
            if need[a] > attributes[a]:
                short.append({"slot": item["slot"], "attribute": a, "needs": need[a], "has": attributes[a]})
    return short, asked
