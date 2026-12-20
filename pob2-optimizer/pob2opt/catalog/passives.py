"""Project passive node stats into character modifier rows (#237, #259).

Reads client rows only. The rows of a node stat come from the client stat lexicon (`client_stats.derive`: the Stats
table and the stat description text of the snapshot). A stat the lexicon cannot read is reported as a refusal with its
reason, never dropped silently. The hand stat table that preceded the lexicon is retired from the engine; it is kept
under scripts/ as a test reference (see the inventory spec under docs/specs).
"""
from __future__ import annotations

from ..chayula.client import read_tables
from ..domain.identity import content_hash
from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["PassiveIndex", "capture", "check_tree", "derive_all", "load", "node_modifiers", "project_overrides", "project_passives",
           "resolve_node"]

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


def project_overrides(tables: dict) -> dict:
    """Class and ascendancy replacements of passive nodes (switchable nodes), from the client override tables.

    Returns {"characters": [name], "ascendancies": [id], "class": [{character, id, node, to}],
    "ascendancy": [{ascendancy, node, to}]}: `node` and `to` are graph ids; the first two lists name every class and
    ascendancy, with or without options. A build of the character (or ascendancy) reads the stats of `to` where it has `node` allocated.
    """
    nodes = _table(tables, "PassiveSkills")
    chars = _table(tables, "Characters")
    ascs = _table(tables, "Ascendancy")

    def graph(ref, ctx):
        r = _row(nodes, _idx(ref, len(nodes), ctx), "PassiveSkills")
        return _int(_field(r, "PassiveSkillGraphId", ctx), ctx)

    out = {"characters": [_str(_field(c, "Name", "Characters"), "Characters.Name") for c in chars],
           "ascendancies": [_str(_field(a, "Id", "Ascendancy"), "Ascendancy.Id") for a in ascs],
           "class": [], "ascendancy": []}
    for i, r in enumerate(_table(tables, "ClassPassiveSkillOverrides")):
        ctx = f"ClassPassiveSkillOverrides[{i}]"
        c = _row(chars, _idx(_field(r, "CharacterToOverrideFor", ctx), len(chars), ctx), "Characters")
        out["class"].append({"character": _str(_field(c, "Name", ctx), ctx), "id": _str(_field(c, "Id", ctx), ctx),
                             "node": graph(_field(r, "SkillToOverride", ctx), ctx),
                             "to": graph(_field(r, "Override", ctx), ctx)})
    for i, r in enumerate(_table(tables, "AscendancyPassiveSkillOverrides")):
        ctx = f"AscendancyPassiveSkillOverrides[{i}]"
        a = _row(ascs, _idx(_field(r, "AscendancyToOverrideFor", ctx), len(ascs), ctx), "Ascendancy")
        out["ascendancy"].append({"ascendancy": _str(_field(a, "Id", ctx), ctx),
                                  "node": graph(_field(r, "SkillToOverride", ctx), ctx),
                                  "to": graph(_field(r, "Override", ctx), ctx)})
    return out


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
    overrides: dict | None = None    # {"class": {name: {node: to}}, "ascendancy": {id: {node: to}}}; None: schema /2
    tree: object = None              # passive_tree.TreeIndex (on-tree set and connections); None: schema /2 and /3


def resolve_node(index, graph, character=None, ascendancy=None):
    """Graph id whose stats a build reads where it has node `graph` allocated.

    A switchable node reads the option of the build's class, else of its ascendancy; any other node reads itself. The class-first
    order is arbitrary: the client data has no node with both a class and an ascendancy option.
    With neither given, nothing is switched (the default reading).
    """
    if character is None and ascendancy is None:
        return graph
    table = getattr(index, "overrides", None)
    if table is None:
        raise ValueError("passive index has no node options (capture it with overrides, catalog.passives/3)")
    for kind, key in (("class", character), ("ascendancy", ascendancy)):
        if key is None:
            continue
        if key not in table[kind]:
            raise ValueError(f"unknown {kind} {key!r}")
        if graph in table[kind][key]:
            return table[kind][key][graph]
    return graph


def node_modifiers(index: dict, allocated, character=None, ascendancy=None, tree="") -> dict:
    """Modifier rows and refusals for a set of allocated graph ids.

    Returns {"rows": [...], "refusals": [{source, stat, value, reason}]}. A row is the client lexicon's
    (`client_stats.rows`: the shape of the hand rows plus `requires`, and `scale` or `unapplied` when set). A stat the
    lexicon refuses is reported with its reason; its node still contributes the stats that are read. The consumers
    decide which rows apply (conditions, weapon classes, scales and names they do not read stay unapplied).

    character (client class name, e.g. "Witch") and ascendancy (client id, e.g. "Witch3b") resolve switchable nodes
    to the option of that class or ascendancy (`resolve_node`); the row source stays `passive:<allocated id>`.
    Without them the default node is read.

    tree (opt-in, needs the tree of schema /4): "on-tree" refuses a node that is not on the current passive tree;
    "connected" also refuses a node that no allocated path joins to the character's start (`character` is then
    required; see catalog.passive_tree). A refusal raises ValueError with the reasons. The default "" checks nothing.
    """
    from . import client_stats
    derived = getattr(index, "derived", None)
    ids = list(allocated)
    if len(set(ids)) != len(ids):
        raise ValueError("allocated ids repeat")
    if tree:
        check_tree(index, ids, tree, character, ascendancy)
    rows, refusals = [], []
    for graph in sorted(ids):
        if isinstance(graph, bool) or not isinstance(graph, int) or graph not in index:
            raise ValueError(f"unknown passive node {graph!r}")
        for stat, value in index[resolve_node(index, graph, character, ascendancy)]["stats"]:
            source = f"passive:{graph}"
            if derived is None:
                raise ValueError("passive index has no client stat text (use catalog.passives.load)")
            result = derived.get(stat) or {"templates": None, "reason": NO_STAT_TEXT}
            if result["templates"]:
                rows += client_stats.rows(stat, value, source, result)
            else:
                refusals.append({"source": source, "stat": stat, "value": value, "reason": result["reason"]})
    return {"rows": rows, "refusals": refusals}


def check_tree(index, allocated, tree, character=None, ascendancy=None):
    """Raise ValueError with every reason when `allocated` fails the tree check `tree` ("on-tree" or "connected")."""
    from . import passive_tree
    if tree not in passive_tree.MODES[1:]:
        raise ValueError(f"unknown tree check {tree!r}")
    if getattr(index, "tree", None) is None:
        raise ValueError("passive index has no tree (capture it with the tree, catalog.passives/4)")
    for g in allocated:
        if isinstance(g, bool) or not isinstance(g, int) or g not in index:
            raise ValueError(f"unknown passive node {g!r}")
    reasons = passive_tree.check(index.tree, allocated, tree, character, ascendancy)
    if reasons:
        raise ValueError("; ".join(reasons))


SCHEMA = "catalog.passives/2"
SCHEMA_OPTIONS = "catalog.passives/3"    # /2 plus `overrides` (switchable nodes)
SCHEMA_TREE = "catalog.passives/4"       # /3 plus `tree` (on-tree set, connections, starts)
_ROW_KEYS = ("Id", "IsLocal", "IsWeaponLocal", "Semantic")


def capture(install, tools, overrides=False, tree=False):
    """Snapshot of the passives. overrides=True adds the node options and gives schema /3; otherwise /2 as before.
    tree=True adds the node options and the passive tree (catalog.passive_tree) and gives schema /4."""
    from . import client_stats
    build, versions, digest, raw = read_tables(install, tools, extended=True)
    index = project_passives(raw["tables"])
    _, _, _, wide = read_tables(install, tools, stats=True)
    data = client_stats.project(wide)
    wanted = sorted({s for n in index.values() for s, _ in n["stats"]})
    stat_text = {s: {"row": ({k: data["stats"][s][k] for k in _ROW_KEYS} if s in data["stats"] else None),
                     "entry": data["text"].get(s)} for s in wanted}
    out = {"schema": SCHEMA,
           "sources": {"steam_build": build, "tools": versions, "schema_sha256": digest,
                       "files": raw["files"], "bundles": raw["bundles"]},
           "nodes": [index[g] for g in sorted(index)], "stat_text": stat_text}
    if overrides or tree:
        _, _, _, opt = read_tables(install, tools, overrides=True)
        found = project_overrides(opt["tables"])
        out["schema"] = SCHEMA_OPTIONS
        out["overrides"] = {"characters": sorted(found["characters"]), "ascendancies": sorted(found["ascendancies"]),
                            "class": sorted(found["class"], key=lambda o: (o["id"], o["node"])),
                            "ascendancy": sorted(found["ascendancy"], key=lambda o: (o["ascendancy"], o["node"]))}
    if tree:
        from ..chayula.client import read_files
        from . import passive_tree
        _, _, _, files = read_files(install, tools, ("bin:" + passive_tree.GRAPH,), passive_tree.TABLES)
        out["schema"] = SCHEMA_TREE
        out["tree"] = passive_tree.project_tree(files)
        out["sources"] = {**out["sources"], "tree_files": {k: files["files"][k] for k in sorted(files["files"])},
                          "tree_bundles": files["bundles"]}
    return out


def load(snapshot, digest, only=None, lexicon=1):
    """Validate a captured snapshot and return its index (a PassiveIndex: {graph_id: node}, `derived` rows by stat).

    only: a set of stat ids. Any other stat is refused as not pinned (an audit reproducing an older stat list).
    lexicon: the stat lexicon version (1 is the pinned default, 2 is round 3)."""
    from . import client_stats
    if (not isinstance(snapshot, dict) or snapshot.get("schema") not in (SCHEMA, SCHEMA_OPTIONS, SCHEMA_TREE)
            or ("overrides" in snapshot) != (snapshot.get("schema") != SCHEMA)
            or ("tree" in snapshot) != (snapshot.get("schema") == SCHEMA_TREE)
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
    if snapshot["schema"] != SCHEMA:
        index.overrides = _load_overrides(snapshot["overrides"], index)
    if snapshot["schema"] == SCHEMA_TREE:
        from . import passive_tree
        index.tree = passive_tree.load_tree(snapshot["tree"], index, index.overrides)
    index.derived = derive_all(snapshot["stat_text"], only, lexicon)
    return index


def _load_overrides(data, index):
    out = {"class": {}, "ascendancy": {}}
    if not isinstance(data, dict) or set(data) != {"characters", "ascendancies", "class", "ascendancy"}:
        raise ValueError("overrides: malformed")
    for kind, names in (("class", "characters"), ("ascendancy", "ascendancies")):
        for i, n in enumerate(_list(data[names], f"overrides.{names}")):
            out[kind][_text(n, f"overrides.{names}[{i}]")] = {}
    for kind, name in (("class", "character"), ("ascendancy", "ascendancy")):
        for i, o in enumerate(_list(data[kind], f"overrides.{kind}")):
            ctx = f"overrides.{kind}[{i}]"
            if not isinstance(o, dict) or not isinstance(o.get(name), str):
                raise ValueError(f"{ctx}: malformed")
            node, to = _exact_int(o.get("node"), ctx + ".node"), _exact_int(o.get("to"), ctx + ".to")
            if node not in index or to not in index:
                raise ValueError(f"{ctx}: unknown passive node")
            if o[name] not in out[kind]:
                raise ValueError(f"{ctx}: unknown {kind} {o[name]!r}")
            if node in out[kind][o[name]]:
                raise ValueError(f"{ctx}: duplicate option for node {node}")
            out[kind][o[name]][node] = to
    return out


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
    parser.add_argument("--overrides", action="store_true", help="add the switchable node options (schema /3)")
    parser.add_argument("--tree", action="store_true", help="add the node options and the passive tree (schema /4)")
    args = parser.parse_args()
    snapshot = capture(args.install.resolve(), args.tools.resolve(), args.overrides, args.tree)
    print(snapshot["sources"]["steam_build"], content_hash(snapshot))
