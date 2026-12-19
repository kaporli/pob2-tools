"""Character base stats from class and level (#244).

The client `Characters` table gives each class its base life, mana, attributes and unarmed weapon.
Life, mana and accuracy per level, base evasion and the level cap come from the client constants snapshot
(catalog.client_constants: Character.ot, ExperienceLevels), embedded in this snapshot. The attribute bonuses
and the quest rewards have no client source found yet and stay fixed below with their PoB lines
(commit 2e216b1); see docs/specs/client-constants.md.
"""
from __future__ import annotations

import math
from fractions import Fraction

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from . import client_constants

SCHEMA = "catalog.class_base/2"
_FIELDS = (("id", "Id"), ("name", "Name"), ("integer_id", "IntegerId"), ("base_life", "BaseMaxLife"),
           ("base_mana", "BaseMaxMana"), ("strength", "BaseStrength"), ("dexterity", "BaseDexterity"),
           ("intelligence", "BaseIntelligence"), ("unarmed_min", "MinDamage"), ("unarmed_max", "MaxDamage"),
           ("unarmed_speed", "WeaponSpeed"))
ATTRIBUTES = ("Str", "Dex", "Int")
_ATTRIBUTE_FIELD = {"Str": "strength", "Dex": "dexterity", "Int": "intelligence"}

# PoB values with no client source found: attribute bonuses (name -> (value, PoB source)).
UNSOURCED = {
    "life_per_strength": (2, "CalcPerform.lua 706 (1 with HalvesLifeFromStrength, not modeled)"),
    "mana_per_intelligence": (2, "CalcPerform.lua 717"),
    "accuracy_per_dexterity": (6, "Data.lua 250 AccuracyPerDexBase; CalcPerform.lua 712"),
}
# Quest rewards PoB turns on by default (ConfigOptions.lua 56-70, defaultState = true). Data/QuestRewards.lua.
QUEST = {"life": 20, "life_inc_pct": 5, "mana_inc_pct": 5, "spirit": 100}
QUEST_SOURCE = ("QuestRewards.lua: +20 maximum Life (45), 5% increased maximum Life (255), "
                "5% increased Maximum Mana (156), Spirit +30 (26), +30 (105), +40 (281)")
# Character.ot strength_per_level, dexterity_per_level and intelligence_per_level are 0 and not read here.
# Dexterity gives no Evasion and Strength gives no Armour in this PoB (CalcPerform.lua 700-720).


class ClassIndex(dict):
    """{class name: row} with the client constants the snapshot was captured with (`constants`)."""

    constants: client_constants.Constants
    unsourced: dict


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


def capture(install, tools, constants=None):
    """constants: a client_constants snapshot; read from the client when omitted."""
    build, versions, digest, raw = read_tables(install, tools, base=True)
    client = client_constants.capture(install, tools) if constants is None else constants
    if client.get("sources", {}).get("steam_build") != build:
        raise ValueError("client constants snapshot is from another Steam build")
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "client_constants": client, "client_constants_sha256": content_hash(client),
            "constants": {k: v for k, (v, _) in UNSOURCED.items()},
            "quest": dict(QUEST), "classes": project(raw["tables"])}


def load(snapshot, digest):
    """Validate a captured snapshot and return its ClassIndex {class name: row}, with the client constants."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or not isinstance(snapshot.get("classes"), list) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale class base snapshot")
    if (snapshot.get("constants") != {k: v for k, (v, _) in UNSOURCED.items()}
            or snapshot.get("quest") != QUEST):
        raise ValueError("class base snapshot constants differ from this code")
    client = snapshot.get("client_constants")
    if not isinstance(client, dict) or content_hash(client) != snapshot.get("client_constants_sha256"):
        raise ValueError("class base snapshot client constants do not match their hash")
    index = ClassIndex()
    index.constants = client_constants.load(client, snapshot["client_constants_sha256"])
    index.unsourced = {k: v for k, (v, _) in UNSOURCED.items()}
    for row in snapshot["classes"]:
        if not isinstance(row, dict) or set(row) != {k for k, _ in _FIELDS} or row["name"] in index:
            raise ValueError("invalid class base row")
        index[row["name"]] = row
    return index


def _level(level, index):
    top = index.constants.max_level
    if type(level) is not int or not 1 <= level <= top:
        raise ValueError(f"level must be an integer in 1..{top}")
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
    # ModDB.lua 288: the MORE product of a name is rounded to two decimals (Common.lua 732-734).
    more = {a: math.floor(more[a] * 10 ** 2 + 0.5) / 10 ** 2 for a in ATTRIBUTES}
    return {a: max(_rnd(base[a] * ((1 + inc[a] / 100) * more[a])), 0) for a in ATTRIBUTES}


def accuracy(index, class_name, level, rows=()):
    """Base accuracy before skill and gear modifiers: 6 * (level - 1) + 6 * Dex (CalcSetup.lua 977, CalcPerform.lua 712)."""
    return index.constants.accuracy_rating_per_level * (_level(level, index) - 1) \
        + index.unsourced["accuracy_per_dexterity"] * attributes(index, class_name, rows)["Dex"]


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
    c, k = index.constants, index.unsourced
    row, level = _class(index, class_name), _level(level, index)
    attrs = attributes(index, class_name, rows)
    q = QUEST if quests else dict.fromkeys(QUEST, 0)
    life = row["base_life"] + c.life_per_level * level + k["life_per_strength"] * attrs["Str"] + q["life"]
    mana = row["base_mana"] + c.mana_per_level * level + k["mana_per_intelligence"] * attrs["Int"]
    return {"Life": max(_rnd(life * (1 + q["life_inc_pct"] / 100)), 1),
            "Mana": max(_rnd(mana * (1 + q["mana_inc_pct"] / 100)), 1),
            "EnergyShield": 0, **attrs, "Accuracy": accuracy(index, class_name, level, rows),
            "Evasion": c.base_evasion_rating, "Armour": 0, "Spirit": max(q["spirit"], 1)}


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
