from __future__ import annotations

from dataclasses import dataclass
from heapq import heappush, heappop
from itertools import product, count
from typing import Any, Iterable, Iterator, Mapping, NamedTuple, Optional

from ..domain.identity import content_hash


class PlanError(ValueError):
    pass


@dataclass(frozen=True)
class PassiveNode:
    id: str
    point_type: str = "passive"
    cost: int = 1
    locked: bool = False  # always allocated, never refunded, cost still counted
    choices: tuple = ()  # variable attribute options; exactly one is picked when allocated


class PassiveGraph:
    """Undirected graph. Roots are free, always allocated and never part of a state."""

    def __init__(self, nodes: Iterable[PassiveNode], edges: Iterable[tuple], roots: Iterable[str]):
        self.nodes = {}
        for n in nodes:
            if (not isinstance(n.id, str) or not n.id or n.id in self.nodes
                    or not isinstance(n.point_type, str) or not n.point_type
                    or type(n.cost) is not int or n.cost < 1 or type(n.locked) is not bool
                    or len(set(n.choices)) != len(n.choices)
                    or any(not isinstance(ch, str) or not ch for ch in n.choices)):
                raise ValueError(f"invalid or duplicate node {n.id!r}")
            self.nodes[n.id] = n
        self.roots = frozenset(roots)
        adj: dict = {i: set() for i in self.nodes}
        for a, b in edges:
            if a not in adj or b not in adj:
                raise ValueError(f"edge references unknown node: {a!r}, {b!r}")
            if a != b:
                adj[a].add(b)
                adj[b].add(a)
        missing = self.roots - set(self.nodes)
        if not self.roots:
            raise ValueError("missing roots")
        if missing:
            raise ValueError(f"unknown roots: {sorted(missing)}")
        self.adj = {k: tuple(sorted(v)) for k, v in adj.items()}
        self.locked = frozenset(n.id for n in self.nodes.values() if n.locked) - self.roots


@dataclass(frozen=True)
class PassiveSet:
    id: str
    nodes: tuple  # sorted non-root node ids
    choices: tuple  # sorted (node id, choice) pairs
    cost: tuple  # sorted (point type, points) pairs
    refunds: int = 0  # swaps needed from the base state, 0 without a base

    def state(self) -> dict:
        c = dict(self.choices)
        return {n: c.get(n) for n in self.nodes}


class Op(NamedTuple):
    kind: str  # "refund" | "allocate"
    node: str
    choice: Optional[str] = None


def _used(g: PassiveGraph, state: Mapping) -> dict:
    u: dict = {}
    for n in state:
        nd = g.nodes[n]
        u[nd.point_type] = u.get(nd.point_type, 0) + nd.cost
    return u


def _connected(g: PassiveGraph, state: Mapping) -> bool:
    seen = set(g.roots)
    stack = list(seen)
    while stack:
        for m in g.adj[stack.pop()]:
            if m in state and m not in seen:
                seen.add(m)
                stack.append(m)
    return len(seen) == len(g.roots) + len(state)


def _valid(g: PassiveGraph, budgets: Mapping, state: Mapping) -> bool:
    if not g.locked <= state.keys() or g.roots & state.keys():
        return False
    for n, value in state.items():
        if n not in g.nodes or value not in (g.nodes[n].choices or (None,)):
            return False
    if any(budgets.get(t, 0) < v for t, v in _used(g, state).items()):
        return False
    return _connected(g, state)


def _limits(budgets, swaps=None):
    for limit in [*budgets.values(), *([] if swaps is None else [swaps])]:
        if type(limit) is not int or limit < 0:
            raise PlanError("invalid budget")


def enumerate_sets(
    g: PassiveGraph,
    budgets: Mapping,
    *,
    base: Optional[Mapping] = None,
    max_swaps: Optional[int] = None,
) -> list:
    """All rooted connected sets within per-point-type budgets (missing type = 0).

    Each node set appears once; each attribute selection is a separate set.
    With `base` (id -> choice) and `max_swaps`, keep sets needing at most that many refunds.
    """
    _limits(budgets, max_swaps)
    if base is not None and not _valid(g, budgets, base):
        raise PlanError("illegal base")
    out: list = []

    def rec(inc: frozenset, used: dict, front: list, seen: frozenset) -> Iterator:
        if g.locked <= inc:
            yield inc, used
        for i, v in enumerate(front):
            nd = g.nodes[v]
            if used.get(nd.point_type, 0) + nd.cost > budgets.get(nd.point_type, 0):
                continue
            new = [m for m in g.adj[v] if m not in seen]
            u = dict(used)
            u[nd.point_type] = u.get(nd.point_type, 0) + nd.cost
            yield from rec(inc | {v}, u, front[i + 1:] + new, seen | frozenset(new))

    start = sorted({m for r in g.roots for m in g.adj[r]} - g.roots)
    for inc, used in rec(frozenset(), {}, start, g.roots | frozenset(start)):
        ids = sorted(inc)
        opts = [[(n, c) for c in g.nodes[n].choices] for n in ids if g.nodes[n].choices]
        for pick in product(*opts):
            sel = dict(pick)
            refunds = 0
            if base is not None:
                refunds = sum(1 for n, c in base.items() if n not in inc or c != sel.get(n))
                if max_swaps is not None and refunds > max_swaps:
                    continue
                try:
                    ops = _route(g, budgets, base, {n: sel.get(n) for n in ids}, max_swaps)
                except PlanError:
                    continue
                refunds = sum(op.kind == "refund" for op in ops)
            nodes = tuple(ids)
            choices = tuple(sorted(sel.items()))
            out.append(PassiveSet(
                content_hash({"nodes": nodes, "choices": choices}),
                nodes, choices, tuple(sorted(used.items())), refunds))
    out.sort(key=lambda s: (s.nodes, s.choices))
    return out


def _check_alloc_choice(g: PassiveGraph, node: str, choice: Optional[str]) -> None:
    nd = g.nodes[node]
    if (choice not in nd.choices) if nd.choices else (choice is not None):
        raise PlanError(f"invalid choice {choice!r} for {node}")


def plan_swaps(g: PassiveGraph, budgets: Mapping, base: Mapping, target: PassiveSet,
               *, max_swaps: Optional[int] = None) -> list:
    """Minimum-refund route, including temporary connectors when necessary."""
    _limits(budgets, max_swaps)
    tgt = target.state()
    if (len(tgt) != len(target.nodes) or not _valid(g, budgets, base)
            or not _valid(g, budgets, tgt)
            or sorted(target.choices) != sorted((k, v) for k, v in tgt.items() if v is not None)):
        raise PlanError("invalid base or target")
    return _route(g, budgets, base, tgt, max_swaps)


def _route(g, budgets, base, tgt, limit):
    # A* over legal states. Symmetric difference of (node, choice) pairs
    # lower-bounds remaining moves. For fixed endpoints each extra refund
    # also needs one allocation, so fewest moves means fewest refunds.
    if any(base[n] != tgt[n] for n in g.locked):
        raise PlanError("locked choice changed")
    goal = frozenset(tgt.items())
    queue, best, serial = [], {}, count()

    def push(state, ops):
        key = frozenset(state.items())
        if key in best and best[key] <= len(ops):
            return
        estimate = len(ops) + len(key ^ goal)
        if limit is not None and estimate > 2 * limit + len(tgt) - len(base):
            return
        best[key] = len(ops)
        heappush(queue, (estimate, -len(ops), next(serial), state, ops))

    push(dict(base), [])
    while queue:
        _, _, _, cur, ops = heappop(queue)
        if cur == tgt:
            return ops
        if best[frozenset(cur.items())] < len(ops):
            continue
        for n in sorted(cur.keys() - g.locked):
            nxt = cur.copy()
            del nxt[n]
            if _connected(g, nxt):
                push(nxt, ops + [Op("refund", n)])
        boundary = {m for n in g.roots | cur.keys() for m in g.adj[n]}
        used = _used(g, cur)
        for n in sorted(boundary - cur.keys() - g.roots):
            nd = g.nodes[n]
            if used.get(nd.point_type, 0) + nd.cost > budgets.get(nd.point_type, 0):
                continue
            # A temporary node's selection affects neither cost nor connectivity.
            ch = tgt.get(n, (nd.choices or (None,))[0])
            push({**cur, n: ch}, ops + [Op("allocate", n, ch)])
    raise PlanError("no legal swap order within budget")


def replay(g: PassiveGraph, budgets: Mapping, base: Mapping, ops: Iterable[Op]) -> dict:
    """Apply ops to base, rejecting any illegal or disconnected intermediate state."""
    _limits(budgets)
    if not _valid(g, budgets, base):
        raise PlanError("illegal base")
    cur = dict(base)
    for op in ops:
        kind, n, ch = op
        if n not in g.nodes or n in g.roots:
            raise PlanError(f"cannot change {n!r}")
        if kind == "refund":
            if n not in cur:
                raise PlanError(f"{n} is not allocated")
            if n in g.locked:
                raise PlanError(f"{n} is locked")
            del cur[n]
        elif kind == "allocate":
            if n in cur:
                raise PlanError(f"{n} is already allocated")
            _check_alloc_choice(g, n, ch)
            cur[n] = ch
        else:
            raise PlanError(f"unknown op {kind!r}")
        if not _valid(g, budgets, cur):
            raise PlanError(f"illegal state after {tuple(op)}")
    return cur


@dataclass(frozen=True)
class TableMeta:
    """Explicit column and type mapping for normalized #148 tables."""
    point_types: Mapping  # node type value -> point type name (unmapped types are an error)
    roots: tuple = ()
    id_key: str = "id"
    type_key: str = "kind"
    cost_key: Optional[str] = None
    choices_key: Optional[str] = None
    locked_key: Optional[str] = None
    root_key: Optional[str] = None
    src_key: str = "a"
    dst_key: str = "b"


def from_tables(tables: Any, meta: TableMeta) -> PassiveGraph:
    """Build a graph from `tables.nodes` / `tables.edges` (or mapping keys) of row mappings."""
    get = (lambda k: tables[k]) if isinstance(tables, Mapping) else (lambda k: getattr(tables, k))
    nodes, roots = [], set(meta.roots)
    for row in get("nodes"):
        for k in (meta.id_key, meta.type_key):
            if row.get(k) is None:
                raise ValueError(f"node row missing field {k!r}: {dict(row)!r}")
        nid, typ = str(row[meta.id_key]), row[meta.type_key]
        if typ not in meta.point_types:
            raise ValueError(f"node {nid}: type {typ!r} has no point type in metadata")
        cost = row.get(meta.cost_key) if meta.cost_key else None
        ch = row.get(meta.choices_key) if meta.choices_key else None
        if ch is not None and not isinstance(ch, (tuple, list)):
            raise ValueError(f"invalid choices for {nid}")
        if meta.cost_key and cost is None:
            raise ValueError(f"missing cost for {nid}")
        nodes.append(PassiveNode(
            nid, meta.point_types[typ], 1 if cost is None else cost,
            row.get(meta.locked_key, False) if meta.locked_key else False,
            tuple(ch) if ch else ()))
        if meta.root_key and row.get(meta.root_key):
            roots.add(nid)
    edges = []
    for row in get("edges"):
        for k in (meta.src_key, meta.dst_key):
            if row.get(k) is None:
                raise ValueError(f"edge row missing field {k!r}: {dict(row)!r}")
        edges.append((str(row[meta.src_key]), str(row[meta.dst_key])))
    return PassiveGraph(nodes, edges, roots)
