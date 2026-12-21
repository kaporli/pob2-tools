"""Maximum item quality from the client (opt-in item quality, #305).

The client item metadata gives `Quality { max_quality = N }` on the weapon and the armour abstract items (shields and
foci inherit the armour one). Leaf base items have no metadata file of their own in the bundles, so the maximum is per
group, not per base. The client holds no table of what a point of quality does: the form of the effect is an engine model choice
(`combat.modifiers.local_ranges`, `combat.defences.item_defences`).
The size of that effect is client text (KeywordPopups `Quality`): "Martial Weapons gain 1% more Physical damage per Quality.
Armours gain 1% more Armour, Evasion, Energy Shield and Ward per Quality", up to a default maximum of 20% (`PER_QUALITY_PCT`). Stat ids `local_quality_does_not_increase_damage` and
`local_quality_does_not_increase_defences` exist; no item mod modeled here carries them.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash
from . import client_values, client_values_pinned

SCHEMA = "catalog.item_quality/1"
PER_QUALITY_PCT = client_values.load(client_values_pinned.SNAPSHOT, client_values_pinned.DIGEST)["values"]["quality"]["per_quality_pct"]
GROUPS = {"weapon": ("Metadata/Items/Weapons/AbstractWeapon.it",),
          "armour": ("Metadata/Items/Armours/AbstractArmour.it",)}
# Abstract items between the group root and the leaves: none may set a maximum of its own.
INTERMEDIATE = ("Metadata/Items/Weapons/OneHandWeapons/AbstractOneHandWeapon.it",
                "Metadata/Items/Weapons/TwoHandWeapons/AbstractTwoHandWeapon.it",
                "Metadata/Items/Armours/Shields/AbstractShield.it", "Metadata/Items/Armours/Gloves/AbstractGloves.it",
                "Metadata/Items/Armours/BodyArmours/AbstractBodyArmour.it", "Metadata/Items/Armours/Focus/AbstractFocus.it")
_MAX = re.compile(r"^\s*max_quality\s*=\s*(\d+)\s*$", re.M)


def read_max(text):
    found = _MAX.findall(text or "")
    return int(found[0]) if len(found) == 1 else None


def capture(install, tools):
    paths = [p for ps in GROUPS.values() for p in ps] + list(INTERMEDIATE)
    build, versions, digest, raw = read_files(install, tools, paths)
    text = raw["contents"]
    out = {}
    for group, ps in GROUPS.items():
        value = read_max(text.get(ps[0]))
        if value is None or value <= 0:
            raise ValueError(f"{ps[0]}: no single max_quality")
        out[group] = value
    for p in INTERMEDIATE:
        if text.get(p) is not None and read_max(text[p]) is not None:
            raise ValueError(f"{p}: sets its own max_quality")
    return {"schema": SCHEMA, "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                                          "files": raw["files"], "bundles": raw["bundles"]},
            "max_quality": out}


def load(snapshot, digest):
    """{"weapon": n, "armour": n}; a changed or hand-edited snapshot is refused."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA or content_hash(snapshot) != digest
            or not isinstance(snapshot.get("max_quality"), dict) or set(snapshot["max_quality"]) != set(GROUPS)
            or not all(type(v) is int and v > 0 for v in snapshot["max_quality"].values())):
        raise ValueError("invalid or stale item quality snapshot")
    return dict(snapshot["max_quality"])


def check(maxima, group, quality):
    """quality, once it is an int within 0..max for the group; ValueError otherwise."""
    if type(quality) is not int or not 0 <= quality <= maxima[group]:
        raise ValueError(f"item quality {quality!r} is outside 0..{maxima[group]} ({group})")
    return quality


MAX_ADD = "local_maximum_quality_+"        # `{0:+d}% to Maximum Quality`
MAX_SET = "local_maximum_quality_is_%"     # `Maximum Quality is {0}%`
REFUSED = ("local_quality_does_not_increase_damage", "local_quality_does_not_increase_defences")
WEAPON_SLOTS = ("Weapon 1", "Weapon 2")
ARMOUR_SLOTS = ("Helmet", "Body Armour", "Gloves", "Boots")


def group_of(item, weapon_ids):
    """"weapon", "armour" or "other" (jewellery and anything else) for a worn item."""
    slot = item["slot"]
    if slot in WEAPON_SLOTS and item["base_id"] in weapon_ids:
        return "weapon"
    return "armour" if slot in ARMOUR_SLOTS or slot == "Weapon 2" else "other"


def limit(item, weapon_ids, maxima, gear):
    """(group, quality, maximum) of a worn item. Raises ValueError for quality on an item class with none, a quality outside
    0..maximum, or an item mod that stops quality from scaling (`REFUSED`: only the alternate-quality mods carry them, none rolls
    on a dropped item, and what they change is not modeled). The maximum is the client group maximum, plus the item's
    `local_maximum_quality_+` mods, or the value of a `local_maximum_quality_is_%` mod (the larger when several; the client
    gives no rule for combining them). `gear` is the gear mods index. With `gear.itemprops` the two `REFUSED` stats are read instead: the returned quality is 0 for the kind they name."""
    group, quality = group_of(item, weapon_ids), item.get("quality", 0)
    stats = []
    for mod in item.get("mods", ()):
        entry = gear[mod["mod_id"]] if mod.get("mod_id") in gear else None
        if entry is not None:
            stats += [(sid, v) for (sid, _), v in zip(entry["stats"], mod["values"])]
    props = getattr(gear, "itemprops", None)  # opt-in `catalog.item_properties` (#352): those two stats are then read
    for sid, _ in stats:
        if sid in REFUSED and props is None:
            raise ValueError(f"item:{item['slot']}: {sid} is not modeled")
    if group == "other":
        if type(quality) is not int or quality != 0:
            raise ValueError(f"item:{item['slot']}: quality on this item class is not modeled (must be 0)")
        return group, 0, 0
    top = maxima[group] + sum(v for sid, v in stats if sid == MAX_ADD)
    setters = [v for sid, v in stats if sid == MAX_SET]
    if setters:
        top = max(setters)
    if type(quality) is not int or not 0 <= quality <= top:
        raise ValueError(f"item:{item['slot']}: quality {quality!r} is outside 0..{top}; the whole item is refused")
    if props is not None:
        # "Quality does not increase Damage" / "Defences" (client text): the quality of that kind gives nothing.
        ids = {sid for sid, _ in stats}
        if (group == "weapon" and "local_quality_does_not_increase_damage" in ids) or (
                group == "armour" and "local_quality_does_not_increase_defences" in ids):
            return group, 0, top
    return group, quality, top
