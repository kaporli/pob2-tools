"""Maximum item quality from the client (opt-in item quality, #305).

The client item metadata gives `Quality { max_quality = N }` on the weapon and the armour abstract items (shields and
foci inherit the armour one). Leaf base items have no metadata file of their own in the bundles, so the maximum is per
group, not per base. The client holds no table of what a point of quality does: the effect is an engine model choice
(`combat.modifiers.local_ranges`, `combat.defences.item_defences`). Stat ids `local_quality_does_not_increase_damage` and
`local_quality_does_not_increase_defences` exist; no item mod modeled here carries them.
"""
from __future__ import annotations

import re

from ..chayula.client import read_files
from ..domain.identity import content_hash

SCHEMA = "catalog.item_quality/1"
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
