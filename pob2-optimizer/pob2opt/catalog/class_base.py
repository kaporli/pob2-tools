"""Character base stats from class and level (#244).

The client `Characters` table gives each class its base life, mana, attributes and unarmed weapon.
The per-level and per-attribute rules are PoB's (commit 2e216b1): they come from Character.ot, which
this reader does not load, so they are fixed here with their PoB key names and source lines.
"""
from __future__ import annotations

import math
from fractions import Fraction

from ..chayula.client import read_tables
from ..domain.identity import content_hash

SCHEMA = "catalog.class_base/1"
_FIELDS = (("id", "Id"), ("name", "Name"), ("integer_id", "IntegerId"), ("base_life", "BaseMaxLife"),
           ("base_mana", "BaseMaxMana"), ("strength", "BaseStrength"), ("dexterity", "BaseDexterity"),
           ("intelligence", "BaseIntelligence"), ("unarmed_min", "MinDamage"), ("unarmed_max", "MaxDamage"),
           ("unarmed_speed", "WeaponSpeed"))
ATTRIBUTES = ("Str", "Dex", "Int")
_ATTRIBUTE_FIELD = {"Str": "strength", "Dex": "dexterity", "Int": "intelligence"}

# PoB key -> (value, source). Misc.lua is Data/Misc.lua (generated from Character.ot).
CONSTANTS = {
    "life_per_level": (12, "Misc.lua 293; CalcSetup.lua 969: 12 * Level + 16, the 16 is BaseMaxLife in the client"),
    "mana_per_level": (4, "Misc.lua 294; CalcSetup.lua 970: 4 * Level + 30, the 30 is BaseMaxMana in the client"),
    "accuracy_rating_per_level": (6, "Misc.lua 295; CalcSetup.lua 977: 6 * Level - 6"),
    "base_evasion_rating": (7, "Misc.lua 292; CalcSetup.lua 976"),
    "life_per_strength": (2, "CalcPerform.lua 706 (1 with HalvesLifeFromStrength, not modeled)"),
    "mana_per_intelligence": (2, "CalcPerform.lua 717"),
    "accuracy_per_dexterity": (6, "Data.lua 250 AccuracyPerDexBase; CalcPerform.lua 712"),
    "max_level": (100, "CalcSetup.lua 967: Level multiplier = max(1, min(100, level))"),
}
# Quest rewards PoB turns on by default (ConfigOptions.lua 56-70, defaultState = true). Data/QuestRewards.lua.
QUEST = {"life": 20, "life_inc_pct": 5, "mana_inc_pct": 5, "spirit": 100}
QUEST_SOURCE = ("QuestRewards.lua: +20 maximum Life (45), 5% increased maximum Life (255), "
                "5% increased Maximum Mana (156), Spirit +30 (26), +30 (105), +40 (281)")
# Not read by PoB 2e216b1: strength_per_level, dexterity_per_level, intelligence_per_level (Misc.lua 298-300, all 0).
# Dexterity gives no Evasion and Strength gives no Armour in this PoB (CalcPerform.lua 700-720).


def _text(value, where):
    if not isinstance(value, str) or not value:
        raise ValueError(f"{where}: expected nonempty string")
    return value


def _int(value, where, minimum=0):
    if type(value) is not int or value < minimum:
        raise ValueError(f"{where}: expected integer >= {minimum}, got {value!r}")
    return value


def project(tables):
    """Class rows from the decoded Characters table, sorted by integer id. Refuses duplicate ids and names."""
    rows = tables.get("Characters") if isinstance(tables, dict) else None
    if not isinstance(rows, list) or not rows:
        raise ValueError("missing Characters table")
    out = []
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"Characters[{i}]: expected dict")
        where = f"Characters[{i}]"
        item = {}
        for key, column in _FIELDS:
            if column not in row:
                raise ValueError(f"{where}: missing {column}")
            item[key] = (_text if key in ("id", "name") else _int)(row[column], f"{where}.{column}")
        out.append(item)
    for key in ("id", "name"):
        if len({r[key] for r in out}) != len(out):
            raise ValueError(f"Characters: duplicate {key}")
    return sorted(out, key=lambda r: r["integer_id"])


def capture(install, tools):
    build, versions, digest, raw = read_tables(install, tools, base=True)
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "constants": {k: v for k, (v, _) in CONSTANTS.items()},
            "quest": dict(QUEST), "classes": project(raw["tables"])}


def load(snapshot, digest):
    """Validate a captured snapshot and return its index {class name: row}."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or not isinstance(snapshot.get("classes"), list) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale class base snapshot")
    if (snapshot.get("constants") != {k: v for k, (v, _) in CONSTANTS.items()}
            or snapshot.get("quest") != QUEST):
        raise ValueError("class base snapshot constants differ from this code")
    index = {}
    for row in snapshot["classes"]:
        if not isinstance(row, dict) or set(row) != {k for k, _ in _FIELDS} or row["name"] in index:
            raise ValueError("invalid class base row")
        index[row["name"]] = row
    return index


def _level(level):
    if type(level) is not int or not 1 <= level <= CONSTANTS["max_level"][0]:
        raise ValueError(f"level must be an integer in 1..{CONSTANTS['max_level'][0]}")
    return level


def _class(index, name):
    row = index.get(name) if isinstance(name, str) else None
    if row is None:
        raise ValueError(f"unknown class {name!r}")
    return row


def _rnd(x):
    """PoB round (Common.lua 732-738): floor(x + 0.5) on a double."""
    return math.floor(x + 0.5)


def attributes(index, class_name, rows=()):
    """{Str, Dex, Int}: max(round(base * ((1 + INC / 100) * MORE)), 0), CalcPerform.lua 435-438.

    Doubles in PoB's order: calcLib.val (CalcTools.lua 50-57) is base * calcLib.mod, calcLib.mod (16-19) is
    inc * more with inc = 1 + sum / 100 (26-32), and More (ModDB.lua 214-252) multiplies 1 + value / 100 in row order.

    rows: modifier rows (source, name, kind, value, tags_required, keywords_required) as collected for
    typed-hit/4, where they stay unapplied. Only BASE, INC and MORE rows of Str, Dex and Int count.
    A conditional attribute row is refused.
    """
    row = _class(index, class_name)
    base = {a: row[_ATTRIBUTE_FIELD[a]] for a in ATTRIBUTES}
    inc = {a: 0 for a in ATTRIBUTES}
    more = {a: 1.0 for a in ATTRIBUTES}
    for r in rows:
        name = r["name"]
        if name not in ATTRIBUTES:
            continue
        value = _int(r["value"], f"{r['source']}: {name} value", -10**9)
        if r["tags_required"] or r["keywords_required"]:
            raise ValueError(f"{r['source']}: conditional {name} row")
        if r["kind"] == "BASE":
            base[name] += value
        elif r["kind"] == "INC":
            inc[name] += value
        elif r["kind"] == "MORE":
            more[name] *= 1 + value / 100
        else:
            raise ValueError(f"{r['source']}: unsupported {name} {r['kind']}")
    return {a: max(_rnd(base[a] * ((1 + inc[a] / 100) * more[a])), 0) for a in ATTRIBUTES}


def accuracy(index, class_name, level, rows=()):
    """Base accuracy before skill and gear modifiers: 6 * (level - 1) + 6 * Dex (CalcSetup.lua 977, CalcPerform.lua 712)."""
    c = {k: v for k, (v, _) in CONSTANTS.items()}
    return c["accuracy_rating_per_level"] * (_level(level) - 1) \
        + c["accuracy_per_dexterity"] * attributes(index, class_name, rows)["Dex"]


_ATTRIBUTE_WORDS = ("strength", "dexterity", "intelligence", "attribute")


def incomplete(refused, partial):
    """Sources of refused or partial stats that name an attribute: their rows are missing from `attributes`.

    refused: (source, stat ids joined by commas, reason); partial: (source, stat ids), as on the hit breakdown.
    """
    return tuple(sorted({s for s, stats, *_ in list(refused) + list(partial)
                         if any(w in (stats if isinstance(stats, str) else ",".join(stats)) for w in _ATTRIBUTE_WORDS)}))


def character(index, class_name, level, rows=(), quests=True):
    """A naked character as PoB shows it: Life, Mana, EnergyShield, Str, Dex, Int, Accuracy, Evasion, Armour, Spirit.

    Life and Mana are base * (1 + INC / 100) in doubles, rounded (CalcDefence.lua 74-103: no conversion, extra or
    total, so (base * 1 + 0) * (1 + inc / 100) * 1 + 0); a result is at least 1.
    Life base = BaseMaxLife + 12 * level + 2 * Str; Mana base = BaseMaxMana + 4 * level + 2 * Int.
    PoB's 12 * level + 16 and 4 * level + 30 read 16 and 30 from the client bases.
    quests: PoB's default-on quest rewards (+20 Life, 5% increased Life and Mana, +100 Spirit).
    """
    c = {k: v for k, (v, _) in CONSTANTS.items()}
    row, level = _class(index, class_name), _level(level)
    attrs = attributes(index, class_name, rows)
    q = QUEST if quests else dict.fromkeys(QUEST, 0)
    life = row["base_life"] + c["life_per_level"] * level + c["life_per_strength"] * attrs["Str"] + q["life"]
    mana = row["base_mana"] + c["mana_per_level"] * level + c["mana_per_intelligence"] * attrs["Int"]
    return {"Life": max(_rnd(life * (1 + q["life_inc_pct"] / 100)), 1),
            "Mana": max(_rnd(mana * (1 + q["mana_inc_pct"] / 100)), 1),
            "EnergyShield": 0, **attrs, "Accuracy": accuracy(index, class_name, level, rows),
            "Evasion": c["base_evasion_rating"], "Armour": 0, "Spirit": max(q["spirit"], 1)}


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
