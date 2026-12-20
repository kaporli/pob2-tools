"""Which passive rows are on the current tree, and how the tree is connected (#303).

Client data only. The default passive skill graph file (Metadata/PassiveSkillGraph.psg, named by the PassiveSkillTrees
row "Default") lists every node of the tree and its connections. The PassiveSkills table holds 10948 rows; the graph holds
5615 of them. Of those, the nodes of ascendancies the client marks unused (Disabled, or a name starting with
"[DNT-UNUSED]") are left out: no class can take them. The rest is the on-tree set.

Class starts are the graph roots; the PassiveSkills `Characters` column says which characters start at which root. An
ascendancy start is a node with IsAscendancyStartingNode and an Ascendancy link. A node with no connection at all (quest
rewards, anoint-only rows, extra jewel sockets) is on the tree but detached: it is granted, not walked to.
"""
from __future__ import annotations

import base64
import struct
from collections import defaultdict

from .weapons import _field, _idx, _int, _row, _str, _table

__all__ = ["GRAPH", "TABLES", "TreeIndex", "check", "load_tree", "parse_graph", "project_tree"]

GRAPH = "Metadata/PassiveSkillGraph.psg"
UNUSED_PREFIX = "[DNT-UNUSED]"
TABLES = (("PassiveSkills", ("PassiveSkillGraphId", "Ascendancy", "IsAscendancyStartingNode", "Characters")),
          ("Ascendancy", ("Id", "Name", "Disabled")), ("Characters", ("Name",)))
MODES = ("", "on-tree", "connected")
_TREE_KEYS = {"graph", "unused_ascendancies", "nodes", "edges", "starts", "ascendancy_starts"}


def parse_graph(data: bytes) -> dict:
    """{"roots": [id], "nodes": {id: [linked id]}} of a version 3 passive skill graph. The whole file must be consumed."""
    pos = 0

    def take(fmt):
        nonlocal pos
        size = struct.calcsize(fmt)
        if pos + size > len(data):
            raise ValueError("passive graph: truncated")
        value = struct.unpack_from("<" + fmt, data, pos)[0]
        pos += size
        return value

    if take("B") != 3:
        raise ValueError("passive graph: unsupported version")
    take("B")
    for _ in range(take("B")):
        take("B")
    roots = []
    for _ in range(take("I")):
        root = take("Q")
        if root >> 32:
            raise ValueError("passive graph: root id out of range")
        roots.append(root)
    nodes: dict = {}
    for _ in range(take("I")):
        for fmt in ("f", "f", "I", "I", "B"):
            take(fmt)
        for _ in range(take("I")):
            node = take("I")
            take("I")
            take("I")
            if node in nodes:
                raise ValueError(f"passive graph: duplicate node {node}")
            links = []
            for _ in range(take("I")):
                links.append(take("I"))
                take("i")
            nodes[node] = links
    if pos != len(data):
        raise ValueError("passive graph: trailing bytes")
    if any(link not in nodes for links in nodes.values() for link in links):
        raise ValueError("passive graph: a link leaves the graph")
    if any(root not in nodes for root in roots):
        raise ValueError("passive graph: a root is not a node")
    return {"roots": roots, "nodes": nodes}


def project_tree(raw: dict) -> dict:
    """The snapshot's `tree` section from `chayula.client.read_files` output read with `TABLES` and `bin:` + GRAPH."""
    if GRAPH not in raw.get("binary", {}):
        raise ValueError(f"{GRAPH} not found in the client")
    graph = parse_graph(base64.b64decode(raw["binary"][GRAPH]))
    tables = raw["tables"]
    rows = _table(tables, "PassiveSkills")
    ascs = _table(tables, "Ascendancy")
    chars = _table(tables, "Characters")
    unused = sorted(_str(_field(a, "Id", "Ascendancy"), "Ascendancy.Id") for a in ascs
                    if _field(a, "Disabled", "Ascendancy") is True
                    or _str(_field(a, "Name", "Ascendancy"), "Ascendancy.Name").startswith(UNUSED_PREFIX))
    by_graph = {}
    for i in range(len(rows)):
        ctx = f"PassiveSkills[{i}]"
        by_graph[_int(_field(_row(rows, i, "PassiveSkills"), "PassiveSkillGraphId", ctx), ctx)] = _row(rows, i, "PassiveSkills")

    def ascendancy(row, ctx):
        ref = _field(row, "Ascendancy", ctx)
        return None if ref is None else _str(_field(_row(ascs, _idx(ref, len(ascs), ctx), "Ascendancy"), "Id", ctx), ctx)

    keep, starts, asc_starts = set(), [], []
    for node in graph["nodes"]:
        if node not in by_graph:
            raise ValueError(f"passive graph node {node} is not a PassiveSkills row")
        row, ctx = by_graph[node], f"PassiveSkills graph {node}"
        asc = ascendancy(row, ctx)
        if asc in unused:
            continue
        keep.add(node)
        if _field(row, "IsAscendancyStartingNode", ctx) is True:
            if asc is None:
                raise ValueError(f"{ctx}: ascendancy start without an ascendancy")
            asc_starts.append({"node": node, "ascendancy": asc})
    for root in graph["roots"]:
        names = [_str(_field(_row(chars, _idx(c, len(chars), "Characters"), "Characters"), "Name", "Characters"), "Characters.Name")
                 for c in _field(by_graph[root], "Characters", f"PassiveSkills graph {root}")]
        starts.append({"node": root, "characters": sorted(names)})
    edges = sorted({tuple(sorted((a, b))) for a, links in graph["nodes"].items() for b in links
                    if a != b and a in keep and b in keep})
    return {"graph": GRAPH, "unused_ascendancies": unused, "nodes": sorted(keep), "edges": [list(e) for e in edges],
            "starts": sorted(starts, key=lambda s: s["node"]),
            "ascendancy_starts": sorted(asc_starts, key=lambda s: s["node"])}


class TreeIndex:
    """The on-tree set and its connections. `nodes`: frozenset of graph ids; `adj`: {id: set of linked ids}; `start`:
    {character name: its root}; `ascendancy_start`: {ascendancy id: its start node}; `roots`: every class root."""

    def __init__(self, nodes, adj, start, ascendancy_start, roots):
        self.nodes, self.adj, self.start = nodes, adj, start
        self.ascendancy_start, self.roots = ascendancy_start, roots

    def detached(self, node):
        """A node with no connection: granted (quest, anointment, socket), not walked to."""
        return not self.adj.get(node)


def load_tree(tree, index, overrides) -> TreeIndex:
    """Validate a snapshot's `tree` section against the node index and the node options, and build its TreeIndex."""
    if not isinstance(tree, dict) or set(tree) != _TREE_KEYS or tree["graph"] != GRAPH:
        raise ValueError("tree: malformed")

    def ints(v, ctx):
        if not isinstance(v, list) or any(isinstance(x, bool) or not isinstance(x, int) for x in v) or v != sorted(set(v)):
            raise ValueError(f"{ctx}: expected a sorted list of distinct integers")
        return v

    nodes = ints(tree["nodes"], "tree.nodes")
    if any(n not in index for n in nodes):
        raise ValueError("tree.nodes: unknown passive node")
    nodeset = frozenset(nodes)
    adj = defaultdict(set)
    edges = tree["edges"]
    if not isinstance(edges, list) or edges != sorted(edges):
        raise ValueError("tree.edges: expected a sorted list")
    for i, e in enumerate(edges):
        if (not isinstance(e, list) or len(e) != 2 or any(isinstance(x, bool) or not isinstance(x, int) for x in e)
                or not e[0] < e[1] or e[0] not in nodeset or e[1] not in nodeset):
            raise ValueError(f"tree.edges[{i}]: malformed")
        adj[e[0]].add(e[1])
        adj[e[1]].add(e[0])
    if len({tuple(e) for e in edges}) != len(edges):
        raise ValueError("tree.edges: duplicate edge")
    if not isinstance(tree["unused_ascendancies"], list) or any(
            a not in overrides["ascendancy"] for a in tree["unused_ascendancies"]):
        raise ValueError("tree.unused_ascendancies: unknown ascendancy")
    start, roots = {}, set()
    for i, s in enumerate(tree["starts"]):
        if (not isinstance(s, dict) or set(s) != {"node", "characters"} or s["node"] not in nodeset
                or not isinstance(s["characters"], list) or any(c not in overrides["class"] for c in s["characters"])):
            raise ValueError(f"tree.starts[{i}]: malformed")
        roots.add(s["node"])
        for c in s["characters"]:
            if c in start:
                raise ValueError(f"tree.starts[{i}]: character {c!r} has two starts")
            start[c] = s["node"]
    asc_start = {}
    for i, s in enumerate(tree["ascendancy_starts"]):
        if (not isinstance(s, dict) or set(s) != {"node", "ascendancy"} or s["node"] not in nodeset
                or s["ascendancy"] not in overrides["ascendancy"] or s["ascendancy"] in asc_start):
            raise ValueError(f"tree.ascendancy_starts[{i}]: malformed")
        asc_start[s["ascendancy"]] = s["node"]
    return TreeIndex(nodeset, dict(adj), start, asc_start, frozenset(roots))


def check(tree: TreeIndex, allocated, mode, character=None, ascendancy=None) -> list:
    """Reasons an allocation is refused: [] when it passes. mode "on-tree": every node is on the tree. "connected": also
    every node that has a connection is reached from the character's start through allocated nodes.

    Starts are free: the character's root, and the start of `ascendancy` when given, are walked through without being
    allocated. Other roots are never walked through. A detached node is exempt from the walk."""
    if mode not in MODES[1:]:
        raise ValueError(f"unknown tree check {mode!r}")
    reasons = [f"passive node {g} is not on the passive tree" for g in sorted(allocated) if g not in tree.nodes]
    if mode == "on-tree" or reasons:
        return reasons
    if character not in tree.start:
        raise ValueError(f"unknown character {character!r}: a connectivity check needs a client class name")
    if ascendancy is not None and ascendancy not in tree.ascendancy_start:
        raise ValueError(f"unknown ascendancy {ascendancy!r}")
    free = {tree.start[character]} | ({tree.ascendancy_start[ascendancy]} if ascendancy is not None else set())
    mine = set(allocated)
    seen, stack = set(), [tree.start[character]]
    while stack:
        node = stack.pop()
        if node in seen:
            continue
        seen.add(node)
        stack += [n for n in tree.adj.get(node, ()) if n not in seen and (n in free or (n in mine and n not in tree.roots))]
    return [f"passive node {g} is not connected to the {character} start" for g in sorted(mine - seen)
            if g not in free and not tree.detached(g)]
