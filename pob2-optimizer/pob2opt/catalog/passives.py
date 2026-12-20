"""Project passive node stats into character modifier rows (#237, #259).

Reads client rows only. The rows of a node stat come from the client stat lexicon (`client_stats.derive`: the Stats
table and the stat description text of the snapshot). A stat the lexicon cannot read is reported as a refusal with its
reason, never dropped silently. The hand stat table that preceded the lexicon is retired from the engine; it lives in
`scripts/pob_stat_table.py` as a test reference (see the inventory spec under docs/specs).
"""
from __future__ import annotations

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["PassiveIndex", "capture", "derive_all", "load", "node_modifiers", "project_passives"]

_ELEMENTAL = ("fire", "cold", "lightning")
# Modifier name -> damage types (None: all types).
_DAMAGE = {
    "Damage": None, "PhysicalDamage": ("physical",), "FireDamage": ("fire",),
    "ColdDamage": ("cold",), "LightningDamage": ("lightning",),
    "ChaosDamage": ("chaos",), "ElementalDamage": _ELEMENTAL,
}
_OTHER = frozenset({"CritChance", "CritMultiplier", "Accuracy", "Speed", "Str", "Dex", "Int"})
# Names of the defence stats below. Rows with these names never reach the hit model.
_RESISTS = ("Fire", "Cold", "Lightning", "Chaos")
DEFENCE_NAMES = frozenset({"Life", "Mana", "EnergyShield", "Evasion", "Armour", "ArmourAndEvasion", "Spirit",
                           "ElementalResist", "ElementalResistMax"}
                          | {f"{r}Resist" for r in _RESISTS} | {f"{r}ResistMax" for r in _RESISTS})
# Weapon class names: a row carrying one needs the equipped weapon to be of that class.
WEAPON_FLAGS = ("Axe", "Bow", "Claw", "Crossbow", "Dagger", "Flail", "Mace", "Spear", "Staff", "Sword", "Wand",
                "Warstaff", "Talisman", "Unarmed", "Weapon1H", "Weapon2H", "WeaponMelee", "WeaponRanged")


NO_STAT_TEXT = "stat has no entry in the snapshot text"
PINNED = "not in the pinned stat set"


def _list(v, ctx):
    if not isinstance(v, (list, tuple)):
        raise ValueError(f"{ctx}: expected a list")
    return v


def _exact_int(v, ctx):
    if isinstance(v, bool) or not isinstance(v, int):
        raise ValueError(f"{ctx}: expected integer, got {v!r}")
    return v


def _text(v, ctx):
    if not isinstance(v, str):
        raise ValueError(f"{ctx}: expected string")
    return v


def project_passives(tables: dict) -> dict:
    """Return {graph_id: {graph_id, id, name, stats: [[stat_id, value], ...]}}."""
    stats = _table(tables, "Stats")
    nodes = _table(tables, "PassiveSkills")
    out: dict = {}
    for i in range(len(nodes)):
        ctx = f"PassiveSkills[{i}]"
        row = _row(nodes, i, "PassiveSkills")
        graph = _int(_field(row, "PassiveSkillGraphId", ctx), ctx + ".PassiveSkillGraphId")
        if graph in out:
            raise ValueError(f"{ctx}: duplicate graph id {graph}")
        refs = _list(_field(row, "Stats", ctx), ctx + ".Stats")
        if len(refs) > 7:
            raise ValueError(f"{ctx}: more than 7 stats")
        found = []
        for k, ref in enumerate(refs, 1):
            sid = _str(_field(_row(stats, _idx(ref, len(stats), ctx + ".Stats"), "Stats"), "Id",
                              "Stats"), "Stats.Id")
            found.append([sid, _exact_int(_field(row, f"Stat{k}Value", ctx), f"{ctx}.Stat{k}Value")])
        out[graph] = {"graph_id": graph, "id": _str(_field(row, "Id", ctx), ctx + ".Id"),
                      "name": _text(_field(row, "Name", ctx), ctx + ".Name"), "stats": found}
    return out


class PassiveIndex(dict):
    """{graph_id: node} plus `derived`: {stat id: client_stats.derive() result} for the stats on the nodes."""

    derived: dict


def node_modifiers(index: dict, allocated) -> dict:
    """Modifier rows and refusals for a set of allocated graph ids.

    Returns {"rows": [...], "refusals": [{source, stat, value, reason}]}. A row is the client lexicon's
    (`client_stats.rows`: the shape of the hand rows plus `requires`, and `scale` or `unapplied` when set). A stat the
    lexicon refuses is reported with its reason; its node still contributes the stats that are read. The consumers
    decide which rows apply (conditions, weapon classes, scales and names they do not read stay unapplied).
    """
    from . import client_stats
    derived = getattr(index, "derived", None)
    ids = list(allocated)
    if len(set(ids)) != len(ids):
        raise ValueError("allocated ids repeat")
    rows, refusals = [], []
    for graph in sorted(ids):
        if isinstance(graph, bool) or not isinstance(graph, int) or graph not in index:
            raise ValueError(f"unknown passive node {graph!r}")
        for stat, value in index[graph]["stats"]:
            source = f"passive:{graph}"
            if derived is None:
                raise ValueError("passive index has no client stat text (use catalog.passives.load)")
            result = derived.get(stat) or {"templates": None, "reason": NO_STAT_TEXT}
            if result["templates"]:
                rows += client_stats.rows(stat, value, source, result)
            else:
                refusals.append({"source": source, "stat": stat, "value": value, "reason": result["reason"]})
    return {"rows": rows, "refusals": refusals}


SCHEMA = "catalog.passives/2"
_ROW_KEYS = ("Id", "IsLocal", "IsWeaponLocal", "Semantic")


def capture(install, tools):
    from . import client_stats
    build, versions, digest, raw = read_tables(install, tools, extended=True)
    index = project_passives(raw["tables"])
    _, _, _, wide = read_tables(install, tools, stats=True)
    data = client_stats.project(wide)
    wanted = sorted({s for n in index.values() for s, _ in n["stats"]})
    stat_text = {s: {"row": ({k: data["stats"][s][k] for k in _ROW_KEYS} if s in data["stats"] else None),
                     "entry": data["text"].get(s)} for s in wanted}
    return {"schema": SCHEMA,
            "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                        "files": raw["files"], "bundles": raw["bundles"]},
            "nodes": [index[g] for g in sorted(index)], "stat_text": stat_text}


def load(snapshot, digest, only=None, lexicon=1):
    """Validate a captured snapshot and return its index (a PassiveIndex: {graph_id: node}, `derived` rows by stat).

    only: a set of stat ids. Any other stat is refused as not pinned (an audit reproducing an older stat list).
    lexicon: the stat lexicon version (1 is the pinned default, 2 is round 3)."""
    from . import client_stats
    if (not isinstance(snapshot, dict) or snapshot.get("schema") != SCHEMA
            or not isinstance(snapshot.get("nodes"), list) or not isinstance(snapshot.get("stat_text"), dict)
            or content_hash(snapshot) != digest):
        raise ValueError("invalid or stale passives snapshot")
    index = PassiveIndex()
    for i, n in enumerate(snapshot["nodes"]):
        ctx = f"nodes[{i}]"
        if not isinstance(n, dict) or not isinstance(n.get("stats"), list):
            raise ValueError(f"{ctx}: malformed node")
        g = n.get("graph_id")
        _exact_int(g, ctx + ".graph_id")
        if g in index:
            raise ValueError(f"{ctx}: duplicate graph id {g}")
        _text(n.get("id"), ctx + ".id")
        _text(n.get("name"), ctx + ".name")
        for s in n["stats"]:
            if not (isinstance(s, list) and len(s) == 2 and isinstance(s[0], str)):
                raise ValueError(f"{ctx}: stats must be [str, int]")
            _exact_int(s[1], ctx + ".stats")
        index[g] = n
    index.derived = derive_all(snapshot["stat_text"], only, lexicon)
    return index


def derive_all(stat_text, only=None, lexicon=1):
    """{stat: client_stats.derive() result} for a snapshot's `stat_text`; `only` pins the stat set."""
    from . import client_stats
    lex = client_stats.lexicon(lexicon)
    out = {}
    for stat, item in stat_text.items():
        if not isinstance(item, dict) or set(item) != {"row", "entry"}:
            raise ValueError(f"stat_text[{stat!r}]: malformed")
        if only is not None and stat not in only:
            out[stat] = {"templates": None, "requires": (), "reason": PINNED, "scale": "", "signed": False, "sign": 1}
        else:
            out[stat] = client_stats.derive(stat, item["row"], item["entry"], lex)
    return out


if __name__ == "__main__":
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--install", type=Path, required=True)
    parser.add_argument("--tools", type=Path, required=True)
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve())
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
