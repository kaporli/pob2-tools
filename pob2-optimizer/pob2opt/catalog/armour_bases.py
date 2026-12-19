"""Base defences of armour items from the client (#256).

Client `ArmourTypes` gives each armour, shield and focus base its Armour, Evasion, EnergyShield and Ward.
PoB exports the same four numbers per base (Export/Scripts/bases.lua 328-350) and reads them in
Item.lua calcLocal 2749-2785 as `base.armour`. Item class comes from `BaseItemTypes.ItemClass`.
"""
from __future__ import annotations

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["capture", "find", "load", "project_armour_bases", "SLOT_CLASSES"]

SCHEMA = "catalog.armour_bases/1"
DEFENCES = ("armour", "evasion", "energy_shield", "ward")
_COLUMNS = ("Armour", "Evasion", "EnergyShield", "Ward")
# Item classes (client ItemClasses.Id) a slot can hold, as the PoB base `type` it is checked against.
SLOT_CLASSES = {"Helmet": ("Helmet",), "Body Armour": ("Body Armour",), "Gloves": ("Gloves",),
                "Boots": ("Boots",), "Weapon 2": ("Shield", "TowerShield", "Targe", "CrestShield", "Buckler", "Focus")}  # client shield subclasses


def project_armour_bases(tables: dict) -> list:
    """Armour bases sorted by id: {id, name, item_class, armour, evasion, energy_shield, ward}."""
    at, bt, ic = _table(tables, "ArmourTypes"), _table(tables, "BaseItemTypes"), _table(tables, "ItemClasses")
    out, seen = [], set()
    for i in range(len(at)):
        ctx = f"ArmourTypes[{i}]"
        row = _row(at, i, "ArmourTypes")
        n = _idx(_field(row, "BaseItemType", ctx), len(bt), ctx + ".BaseItemType")
        base, bctx = _row(bt, n, "BaseItemTypes"), f"BaseItemTypes[{n}]"
        base_id = _str(_field(base, "Id", bctx), bctx + ".Id")
        if base_id in seen:
            raise ValueError(f"{ctx}: duplicate base {base_id}")
        seen.add(base_id)
        c = _idx(_field(base, "ItemClass", bctx), len(ic), bctx + ".ItemClass")
        item = {"id": base_id, "name": _str(_field(base, "Name", bctx), bctx + ".Name"),
                "item_class": _str(_field(_row(ic, c, "ItemClasses"), "Id", f"ItemClasses[{c}]"),
                                   f"ItemClasses[{c}].Id")}
        item.update({k: _int(_field(row, col, ctx), f"{ctx}.{col}") for k, col in zip(DEFENCES, _COLUMNS)})
        out.append(item)
    return sorted(out, key=lambda b: b["id"])


def capture(install, tools):
    build, versions, digest, raw = read_tables(install, tools, armour=True)
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "bases": project_armour_bases(raw["tables"])}


def load(snapshot, digest):
    """Validate a captured snapshot and return its index {base id: base}."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or not isinstance(snapshot.get("bases"), list) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale armour bases snapshot")
    index = {}
    for b in snapshot["bases"]:
        if not isinstance(b, dict) or set(b) != {"id", "name", "item_class", *DEFENCES} or b["id"] in index:
            raise ValueError("invalid armour base row")
        index[b["id"]] = b
    return index


def find(index, key):
    """The base whose id is `key`, else the one whose name is `key`; None when unknown, ValueError when
    several bases share the name."""
    if not isinstance(key, str):
        raise ValueError("base key must be a string")
    if key in index:
        return index[key]
    named = [b for b in index.values() if b["name"] == key]
    if len(named) > 1:
        raise ValueError(f"base name {key!r} is ambiguous: {sorted(b['id'] for b in named)}")
    return named[0] if named else None


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
