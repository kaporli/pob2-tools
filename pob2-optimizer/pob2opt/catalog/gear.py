"""Project gear affixes into character modifier rows and local weapon blocks (#238).

Reads client rows only. A worn mod yields global rows (same stat table as the
passives) and, on a weapon, a local block that #239 applies to the weapon base.
Every other stat is reported as a refusal with a reason, never dropped silently.
"""
from __future__ import annotations

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .passives import _DAMAGE, _OTHER, _STATS, _exact_int, _list, _tag_reason, classify as _classify
from .weapons import _field, _idx, _row, _str, _table

__all__ = ["capture", "classify", "item_modifiers", "load", "pob_local", "pob_row", "project_item_mods"]

ITEM_DOMAIN = 1  # every mod in PoB's item list has Domain 1
_STAT_COUNT = 8
WEAPON_SLOTS = ("Weapon 1", "Weapon 2")
SLOTS = WEAPON_SLOTS + ("Helmet", "Body Armour", "Gloves", "Boots", "Amulet", "Ring 1", "Ring 2", "Belt")
_TYPES = ("physical", "fire", "cold", "lightning", "chaos")
_TYPE_NAME = {"physical": "Physical", "fire": "Fire", "cold": "Cold", "lightning": "Lightning",
              "chaos": "Chaos"}

# Global stats whose PoB flag is a KeywordFlag: the skill must have the keyword.
_KEYWORD_STATS = frozenset({"elemental_damage_with_attack_skills_+%"})

# Local stat id -> (block field, damage type or None). Applies to that weapon only.
_LOCAL = {"local_physical_damage_+%": ("physical_increase", None),
          "local_critical_strike_chance": ("crit_base", None),
          "local_critical_strike_chance_+%": ("crit_increase", None),
          "local_attack_speed_+%": ("attack_speed_increase", None),
          "local_accuracy_rating": ("accuracy", None)}
for _t in _TYPES:
    _LOCAL[f"local_minimum_added_{_t}_damage"] = ("added", (_t, 0))
    _LOCAL[f"local_maximum_added_{_t}_damage"] = ("added", (_t, 1))
del _t

# PoB name, type and flags for each local field, as calcLocal reads them (Item.lua).
_LOCAL_POB = {"physical_increase": ("PhysicalDamage", "INC", 0), "crit_base": ("CritChance", "BASE", 0),
              "crit_increase": ("CritChance", "INC", 0), "attack_speed_increase": ("Speed", "INC", 1),
              "accuracy": ("Accuracy", "BASE", 0)}


def classify(stat_id: str) -> str:
    """Reason a stat is refused, or "" when it is modeled (global or local)."""
    if stat_id in _LOCAL:
        return ""
    return _classify(stat_id)


def project_item_mods(tables: dict) -> dict:
    """Return {mod_id: {id, level, granted, stats: [[stat_id, [min, max]], ...]}} for item-domain mods."""
    mods, stats = _table(tables, "Mods"), _table(tables, "Stats")
    out: dict = {}
    for i in range(len(mods)):
        ctx = f"Mods[{i}]"
        row = _row(mods, i, "Mods")
        domain = _exact_int(_field(row, "Domain", ctx), ctx + ".Domain")
        if domain != ITEM_DOMAIN:
            continue
        mod_id = _str(_field(row, "Id", ctx), ctx + ".Id")
        if mod_id in out:
            raise ValueError(f"{ctx}: duplicate mod id {mod_id}")
        granted = _list(_field(row, "GrantedEffectsPerLevel", ctx), ctx + ".GrantedEffectsPerLevel")
        found = []
        for n in range(1, _STAT_COUNT + 1):
            ref = _field(row, f"Stat{n}", ctx)
            if ref is None:
                continue
            sctx = f"{ctx}.Stat{n}"
            sid = _str(_field(_row(stats, _idx(ref, len(stats), sctx), "Stats"), "Id", "Stats"),
                       "Stats.Id")
            rng = _list(_field(row, f"Stat{n}Value", ctx), sctx + "Value")
            if len(rng) != 2:
                raise ValueError(f"{sctx}Value: expected [min, max]")
            lo, hi = _exact_int(rng[0], sctx + "Value"), _exact_int(rng[1], sctx + "Value")
            if hi < lo:
                raise ValueError(f"{sctx}Value: invalid range {lo}..{hi}")
            found.append([sid, [lo, hi]])
        out[mod_id] = {"id": mod_id, "level": _exact_int(_field(row, "Level", ctx), ctx + ".Level"),
                       "granted": bool(granted), "stats": found}
    return out


def _block(slot, base_id):
    return {"slot": slot, "base_id": base_id, "added": {}, "physical_increase": 0, "crit_base": 0,
            "crit_increase": 0, "attack_speed_increase": 0, "accuracy": 0, "sources": []}


def item_modifiers(items, index: dict, weapons) -> dict:
    """Modifier rows, local weapon blocks and refusals for a list of worn items.

    items: [{slot, base_id, mods: [{mod_id, values: [int per stat]}]}]. weapons: the
    ``project_weapons`` list (a worn base is a weapon when its base_id is listed).
    Returns {"rows", "local": {slot: block}, "refusals": [{source, stat, value, reason}]}.
    A modeled local stat on a non-weapon, an unknown mod or slot, or a value outside the
    client range raises. Local blocks carry sums in client units (crit_base in
    hundredths of a percent, increases in percent, added damage as [min, max]).
    """
    weapon_ids = {_str(w.get("base_id") if isinstance(w, dict) else None, "weapon.base_id")
                  for w in _list(weapons, "weapons")}
    rows, refusals, local, slots = [], [], {}, set()
    for n, item in enumerate(_list(items, "items")):
        ctx = f"items[{n}]"
        if not isinstance(item, dict):
            raise ValueError(f"{ctx}: expected an object")
        slot = _field(item, "slot", ctx)
        if slot not in SLOTS:
            raise ValueError(f"{ctx}: unknown slot {slot!r}")
        if slot in slots:
            raise ValueError(f"{ctx}: slot {slot} worn twice")
        slots.add(slot)
        base_id = _str(_field(item, "base_id", ctx), ctx + ".base_id")
        is_weapon = slot in WEAPON_SLOTS and base_id in weapon_ids
        block = local[slot] = _block(slot, base_id) if is_weapon else None
        seen = set()
        for k, mod in enumerate(_list(_field(item, "mods", ctx), ctx + ".mods")):
            mctx = f"{ctx}.mods[{k}]"
            mod_id = _str(_field(mod, "mod_id", mctx), mctx + ".mod_id")
            if mod_id in seen:
                raise ValueError(f"{mctx}: mod {mod_id} repeats on one item")
            seen.add(mod_id)
            if mod_id not in index:
                raise ValueError(f"{mctx}: unknown mod {mod_id}")
            entry = index[mod_id]
            if entry["granted"]:
                raise ValueError(f"{mctx}: {mod_id} grants effects, unsupported")
            values = _list(_field(mod, "values", mctx), mctx + ".values")
            if len(values) != len(entry["stats"]):
                raise ValueError(f"{mctx}: {mod_id} takes {len(entry['stats'])} values")
            source = f"item:{slot}:{mod_id}"
            for (stat, (lo, hi)), value in zip(entry["stats"], values):
                _exact_int(value, f"{mctx}.values")
                if not lo <= value <= hi:
                    raise ValueError(f"{mctx}: {stat} value {value} outside {lo}..{hi}")
                if stat in _LOCAL:
                    if block is None:
                        raise ValueError(f"{mctx}: local stat {stat} on non-weapon {slot} ({base_id})")
                    _add_local(block, stat, value, source)
                elif stat in _STATS:
                    keyword = stat in _KEYWORD_STATS
                    for name, kind, types, tags in _STATS[stat]:
                        rows.append({"source": source, "stat": stat, "name": name, "kind": kind,
                                     "value": value, "damage_types": types,
                                     "tags_required": () if keyword else tags,
                                     "keywords_required": tags if keyword else ()})
                else:
                    refusals.append({"source": source, "stat": stat, "value": value,
                                     "reason": _classify(stat)})
        if block is not None:
            for t, pair in block["added"].items():
                if None in pair:
                    raise ValueError(f"{ctx}: unpaired added {t} damage")
            block["added"] = {t: list(block["added"][t]) for t in sorted(block["added"])}
    return {"rows": rows, "local": {s: b for s, b in local.items() if b is not None},
            "refusals": refusals}


def _add_local(block, stat, value, source):
    field, extra = _LOCAL[stat]
    if field == "added":
        pair = block["added"].setdefault(extra[0], [None, None])
        pair[extra[1]] = (pair[extra[1]] or 0) + value
    else:
        block[field] += value
    if source not in block["sources"]:
        block["sources"].append(source)


def pob_local(block: dict) -> list:
    """The PoB mods (name, type, flags, value) a local block stands for, for parity checks."""
    out = []
    for t, (lo, hi) in block["added"].items():
        out += [(_TYPE_NAME[t] + "Min", "BASE", 0, lo), (_TYPE_NAME[t] + "Max", "BASE", 0, hi)]
    for field, (name, kind, flags) in _LOCAL_POB.items():
        if block[field]:
            # PoB reads local crit base as percent: client hundredths / 100.
            out.append((name, kind, flags, block[field] / 100 if field == "crit_base" else block[field]))
    return out


def _bits(value, bits, table, ctx):
    """Tag names for the set bits of a PoB flag word. Refuse any bit not translated."""
    tags, rest = set(), value
    for name, bit in bits.items():
        if bit & (bit - 1) == 0 and value & bit:
            if name not in table:
                raise ValueError(f"{ctx} {name}")
            tags.add(table[name])
            rest &= ~bit
    if rest:
        raise ValueError(f"{ctx} bits {rest}")
    return tuple(sorted(tags))


_FLAG_TAGS = {"Attack": "Attack", "Spell": "Spell", "Hit": "Hit", "Cast": "Cast",
              "Melee": "Melee", "Area": "Area", "Projectile": "Projectile"}
_KEYWORD_TAGS = {"Attack": "Attack", "Spell": "Spell", "Hit": "Hit"}


def pob_row(mod: dict, flag_bits: dict) -> dict:
    """Translate one PoB mod to the row shape. ModFlag bits give tags_required and
    KeywordFlag bits give keywords_required. Raises ValueError with the refusal reason."""
    if mod["tags"]:
        raise ValueError(_tag_reason(mod["tags"][0]))
    if mod["type"] not in ("INC", "MORE", "BASE"):
        raise ValueError(f"unsupported type {mod['type']}")
    if mod["name"] not in _DAMAGE and mod["name"] not in _OTHER:
        raise ValueError(f"unmodeled modifier {mod['name']}")
    return {"name": mod["name"], "kind": mod["type"], "value": mod["value"],
            "damage_types": _DAMAGE.get(mod["name"]),
            "tags_required": _bits(mod["flags"], flag_bits["ModFlag"], _FLAG_TAGS, "unsupported flag"),
            "keywords_required": _bits(mod["keywordFlags"], flag_bits["KeywordFlag"], _KEYWORD_TAGS,
                                       "unsupported keyword")}


SCHEMA = "catalog.gear_mods/1"


def capture(install, tools):
    build, versions, digest, raw = read_tables(install, tools, extended=True)
    index = project_item_mods(raw["tables"])
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "mods": [index[m] for m in sorted(index)]}


def load(snapshot, digest):
    """Validate a captured snapshot and return its index {mod_id: mod}."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or not isinstance(snapshot.get("mods"), list) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale gear mods snapshot")
    return {m["id"]: m for m in snapshot["mods"]}


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
