"""Character base stats from class and level (#244).

The client `Characters` table gives each class its base life, mana, attributes and unarmed weapon.
Life, mana and accuracy per level, base evasion and the level cap come from the client constants snapshot
(catalog.client_constants: Character.ot, ExperienceLevels), embedded in this snapshot. The campaign quest rewards
come from the embedded campaign rewards snapshot (catalog.campaign_rewards); a scenario names the rewards taken
(`rewards`: "all" for the client preset, None, or a set of reward ids). The attribute bonuses have no client source
found (catalog.engine_constants records what was searched); see docs/specs/client-constants.md.
"""
from __future__ import annotations

import math
from fractions import Fraction

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from . import campaign_rewards, client_constants, engine_constants
from .passives import DEFENCE_NAMES

SCHEMA = "catalog.class_base/3"
_FIELDS = (("id", "Id"), ("name", "Name"), ("integer_id", "IntegerId"), ("base_life", "BaseMaxLife"),
           ("base_mana", "BaseMaxMana"), ("strength", "BaseStrength"), ("dexterity", "BaseDexterity"),
           ("intelligence", "BaseIntelligence"), ("unarmed_min", "MinDamage"), ("unarmed_max", "MaxDamage"),
           ("unarmed_speed", "WeaponSpeed"))
ATTRIBUTES = ("Str", "Dex", "Int")
_ATTRIBUTE_FIELD = {"Str": "strength", "Dex": "dexterity", "Int": "intelligence"}

# Attribute bonuses read from the client text (KeywordPopups): name -> (value, source note). Values come from catalog.client_values.
_SOURCE = "client text (catalog.client_values)"
UNSOURCED = {
    "life_per_strength": (engine_constants.LIFE_PER_STRENGTH, _SOURCE),
    "mana_per_intelligence": (engine_constants.MANA_PER_INTELLIGENCE, _SOURCE),
    "accuracy_per_dexterity": (engine_constants.ACCURACY_PER_DEXTERITY, _SOURCE),
}
# Character.ot strength_per_level, dexterity_per_level and intelligence_per_level are 0 and not read here.
# The model gives no Evasion per Dexterity and no Armour per Strength.


class ClassIndex(dict):
    """{class name: row} with the client constants (`constants`) and campaign rewards (`rewards`) it was captured with."""

    constants: client_constants.Constants
    rewards: campaign_rewards.Rewards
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


def capture(install, tools, constants=None, rewards=None):
    """constants, rewards: client_constants and campaign_rewards snapshots; read from the client when omitted."""
    build, versions, digest, raw = read_tables(install, tools, base=True)
    client = client_constants.capture(install, tools) if constants is None else constants
    if client.get("sources", {}).get("steam_build") != build:
        raise ValueError("client constants snapshot is from another Steam build")
    campaign = campaign_rewards.capture(install, tools) if rewards is None else rewards
    if campaign.get("sources", {}).get("steam_build") != build:
        raise ValueError("class base campaign rewards snapshot is from another Steam build")
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "client_constants": client, "client_constants_sha256": content_hash(client),
            "campaign_rewards": campaign, "campaign_rewards_sha256": content_hash(campaign),
            "constants": {k: v for k, (v, _) in UNSOURCED.items()}, "classes": project(raw["tables"])}


def load(snapshot, digest):
    """Validate a captured snapshot and return its ClassIndex {class name: row}, with the client constants."""
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or not isinstance(snapshot.get("classes"), list) or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale class base snapshot")
    if snapshot.get("constants") != {k: v for k, (v, _) in UNSOURCED.items()}:
        raise ValueError("class base snapshot constants differ from this code")
    client = snapshot.get("client_constants")
    if not isinstance(client, dict) or content_hash(client) != snapshot.get("client_constants_sha256"):
        raise ValueError("class base snapshot client constants do not match their hash")
    campaign = snapshot.get("campaign_rewards")
    if not isinstance(campaign, dict) or content_hash(campaign) != snapshot.get("campaign_rewards_sha256"):
        raise ValueError("class base snapshot campaign rewards do not match their hash")
    index = ClassIndex()
    index.constants = client_constants.load(client, snapshot["client_constants_sha256"])
    index.rewards = campaign_rewards.load(campaign, snapshot["campaign_rewards_sha256"])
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
    """Round half up: floor(x + 0.5) on a double."""
    return math.floor(x + 0.5)


def attributes(index, class_name, rows=()):
    """{Str, Dex, Int}: max(round(base * ((1 + INC / 100) * MORE)), 0).

    Doubles in this order: base * (inc * more), with inc = 1 + sum / 100 and more the product of 1 + value / 100 in row order.

    rows: modifier rows (source, name, kind, value, tags_required, keywords_required) as collected for
    the hit model, where they stay unapplied. Only BASE, INC and MORE rows of Str, Dex and Int count.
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
    # The MORE product of a name is rounded to two decimals.
    more = {a: math.floor(more[a] * 10 ** 2 + 0.5) / 10 ** 2 for a in ATTRIBUTES}
    return {a: max(_rnd(base[a] * ((1 + inc[a] / 100) * more[a])), 0) for a in ATTRIBUTES}


def accuracy(index, class_name, level, rows=(), inherent=frozenset()):
    """Base accuracy before skill and gear modifiers: accuracy per level * (level - 1) + 6 * Dex.
    inherent: the stats that change the attributes' own bonuses (`combat.client_rules.INHERENT`)."""
    attrs = attributes(index, class_name, rows)
    points = attrs["Dex"]
    if inherent:
        from ..combat import client_rules
        points = client_rules.accuracy_points(attrs, inherent)
    return index.constants.accuracy_rating_per_level * (_level(level, index) - 1) \
        + index.unsourced["accuracy_per_dexterity"] * points


_ATTRIBUTE_WORDS = ("strength", "dexterity", "intelligence", "attribute")


def incomplete(refused, partial):
    """Sources of refused or partial stats that name an attribute: their rows are missing from `attributes`.

    refused: (source, stat ids joined by commas, reason); partial: (source, stat ids), as on the hit breakdown.
    """
    return tuple(sorted({s for s, stats, *_ in list(refused) + list(partial)
                         if any(w in (stats if isinstance(stats, str) else ",".join(stats)) for w in _ATTRIBUTE_WORDS)}))


def reward_rows(index, rewards="all"):
    """Rows of the taken campaign rewards that the character totals read, and the stats they leave out.

    rewards: "all" (the client preset), None, or a collection of reward ids (campaign_rewards.select).
    Returns (rows, ignored): rows are plain BASE or INC rows of a defence or attribute name; ignored is
    [(source, stat, reason)] for every other stat (no row, a condition, or a name no total reads)."""
    got = campaign_rewards.rows(index.rewards, campaign_rewards.select(index.rewards, rewards))
    rows = []
    ignored = [(r["source"], r["stat"], r["reason"]) for r in got["refusals"]]
    for r in got["rows"]:
        if r["name"] not in DEFENCE_NAMES and r["name"] not in ATTRIBUTES:
            ignored.append((r["source"], r["stat"], "not a defence stat"))
        elif r.get("unapplied") or r.get("scale") or r["tags_required"] or r["keywords_required"]                 or r.get("weapon_class") or r.get("requires"):
            ignored.append((r["source"], r["stat"], "unapplied or conditional row"))
        elif r["kind"] not in ("BASE", "INC"):
            ignored.append((r["source"], r["stat"], f"{r['name']} {r['kind']} not summed"))
        else:
            rows.append(r)
    return rows, ignored


def _sum(rows, name, kind):
    return sum(r["value"] for r in rows if r["name"] == name and r["kind"] == kind)


def character(index, class_name, level, rows=(), rewards="all"):
    """A naked character: Life, Mana, EnergyShield, Str, Dex, Int, Accuracy, Evasion, Armour, Spirit.

    Life and Mana are base * (1 + INC / 100) in doubles, rounded (no conversion, extra or
    total, so (base * 1 + 0) * (1 + inc / 100) * 1 + 0); a result is at least 1.
    Life base = BaseMaxLife + 12 * level + 2 * Str + BASE rows; Mana base = BaseMaxMana + 4 * level + 2 * Int + BASE rows.
    The 16 and 30 of 12 * level + 16 and 4 * level + 30 are the client bases.
    rewards: the campaign rewards taken ("all", None or reward ids), applied as modifier rows (`reward_rows`).
    """
    c, k = index.constants, index.unsourced
    row, level = _class(index, class_name), _level(level, index)
    taken, _ = reward_rows(index, rewards)
    attrs = attributes(index, class_name, list(rows) + [r for r in taken if r["name"] in ATTRIBUTES])
    life = row["base_life"] + c.life_per_level * level + k["life_per_strength"] * attrs["Str"] + _sum(taken, "Life", "BASE")
    mana = (row["base_mana"] + c.mana_per_level * level + k["mana_per_intelligence"] * attrs["Int"]
            + _sum(taken, "Mana", "BASE"))
    spirit = _sum(taken, "Spirit", "BASE")
    return {"Life": max(_rnd(life * (1 + _sum(taken, "Life", "INC") / 100)), 1),
            "Mana": max(_rnd(mana * (1 + _sum(taken, "Mana", "INC") / 100)), 1),
            "EnergyShield": 0, **attrs, "Accuracy": accuracy(index, class_name, level, list(rows) + [r for r in taken if r["name"] in ATTRIBUTES]),
            "Evasion": c.base_evasion_rating, "Armour": 0,
            "Spirit": max(_rnd(spirit * (1 + _sum(taken, "Spirit", "INC") / 100)), 1)}


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
