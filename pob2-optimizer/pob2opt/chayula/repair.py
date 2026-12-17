"""Finite repair solver: one tree, loadout, weapon set and item per slot under one check.

Every full combination is filtered from scratch on its final state (stock, weapon
activity, cap, demands, required grants, Spirit). Survivors are tried in cost order.
Each needs a legal equip order: an item may be equipped only when its requirements
are met by base + tree + items already equipped, never by itself. Loadout deficits
are logged per step and never prune. Items in weapon slots outside the chosen weapon
set are illegal, so their stats never count. Hitting a limit yields "unresolved",
never "infeasible".
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from itertools import product
from math import prod
from fractions import Fraction
from typing import Callable, Optional


class _N:
    _m = ()  # mapping fields, stored as sorted (key, value) tuples
    _t = ()  # sequence fields, stored as tuples

    def __post_init__(self):
        for f in self._m:
            object.__setattr__(self, f, tuple(sorted(dict(getattr(self, f)).items())))
        for f in self._t:
            object.__setattr__(self, f, tuple(getattr(self, f)))


@dataclass(frozen=True)
class Grant:
    id: str
    enabled: bool = True

    def __post_init__(self):
        if type(self.enabled) is not bool or not isinstance(self.id, str) or not self.id:
            raise ValueError("invalid grant")


@dataclass(frozen=True)
class Tree(_N):
    id: str
    stats: tuple = ()
    cost: int = 0
    _m = ("stats",)


@dataclass(frozen=True)
class Loadout(_N):
    id: str
    demands: tuple = ()  # minimum final stat totals
    grants: tuple = ()  # exact skill ids that must be granted and enabled
    spirit: int = 0  # Spirit reserved
    cost: int = 0
    _m = ("demands",)
    _t = ("grants",)


@dataclass(frozen=True)
class WeaponSet(_N):
    id: str
    slots: tuple = ()  # weapon slots active in this set
    cost: int = 0
    _t = ("slots",)


@dataclass(frozen=True)
class Item(_N):
    id: str
    slot: str
    cost: int = 0
    requires: tuple = ()  # attribute minimums needed at the moment of equipping
    grants: tuple = ()  # Grant or plain skill id
    attrs: tuple = ()
    spirit: int = 0
    weapon: bool = False
    listing: str = ""  # defaults to id; stock is counted per listing
    units: int = 1
    _m = ("requires", "attrs")
    _t = ("grants",)

    def __post_init__(self):
        super().__post_init__()
        if type(self.units) is not int or self.units < 1:
            raise ValueError("invalid units")
        gs = tuple(Grant(g) if isinstance(g, str) else g for g in self.grants)
        object.__setattr__(self, "grants", gs)
        object.__setattr__(self, "listing", self.listing or self.id)


@dataclass(frozen=True)
class Problem(_N):
    items: tuple = ()
    trees: tuple = ()
    loadouts: tuple = ()
    weaponsets: tuple = ()
    base: tuple = ()  # case base stats ("spirit" counts toward Spirit)
    cap: Optional[int] = None  # spend cap
    stock: tuple = ()  # listing -> copies (default 1)
    weapon_slots: tuple = ()  # includes inactive sets outside the search domain
    _m = ("base", "stock")
    _t = ("items", "trees", "loadouts", "weaponsets", "weapon_slots")

    def __post_init__(self):
        super().__post_init__()
        for domain in (self.items, self.trees, self.loadouts, self.weaponsets):
            if len({x.id for x in domain}) != len(domain):
                raise ValueError("duplicate identity")
            for x in domain:
                if not x.id or type(x.cost) not in (int, Fraction) or x.cost < 0:
                    raise ValueError("invalid id or cost")
        if self.cap is not None and (type(self.cap) not in (int, Fraction) or self.cap < 0):
            raise ValueError("invalid cap")
        if any(type(n) is not int or n < 0 for k, n in self.stock):
            raise ValueError("invalid stock")
        for item in self.items:
            if not item.slot or type(item.weapon) is not bool:
                raise ValueError("invalid slot or weapon flag")
        for loadout in self.loadouts:
            if loadout.spirit < 0:
                raise ValueError("invalid reservation")


@dataclass(frozen=True)
class Limits:
    max_combos: int = 200_000
    max_expansions: int = 200_000

    def __post_init__(self):
        if any(type(n) is not int or n < 0 for n in (self.max_combos, self.max_expansions)):
            raise ValueError("invalid search limit")


@dataclass(frozen=True)
class Step:
    item: Optional[str]  # None is the state before any item
    deficits: tuple  # ((name, shortfall), ...) after this step
    spend: int
    left: int  # items still to equip


@dataclass(frozen=True)
class Completion:
    cost: int
    tree: str
    loadout: str
    weapon_set: str
    items: tuple  # item ids in legal equip order
    steps: tuple
    stock_left: tuple


@dataclass(frozen=True)
class Result:
    status: str  # "solved", "infeasible" or "unresolved"
    completions: tuple  # every verified completion at the lowest cost reached
    combos: int  # combinations examined
    expansions: int  # equip attempts made
    remaining: int  # unresolved alternatives at a search limit
    hit: str  # "", "combos" or "expansions"
    attempts: tuple  # (label, item id, requirements met) per attempted expansion
    cost_pruned: int = 0


class _Stop(Exception):
    pass


def _alts(p):
    return (p.trees or (Tree("-"),), p.loadouts or (Loadout("-"),),
            p.weaponsets or (WeaponSet("-"),))


def _tot(p, t, eq):
    d = dict(p.base)
    for k, v in t.stats:
        d[k] = d.get(k, 0) + v
    for i in eq:
        for k, v in i.attrs:
            d[k] = d.get(k, 0) + v
        d["spirit"] = d.get("spirit", 0) + i.spirit
    return d


def _def(tot, l, eq):
    d = {k: v - tot.get(k, 0) for k, v in l.demands if tot.get(k, 0) < v}
    have = {g.id for i in eq for g in i.grants if g.enabled}
    d.update({"grant:" + g: 1 for g in l.grants if g not in have})
    if tot.get("spirit", 0) < l.spirit:
        d["spirit"] = l.spirit - tot.get("spirit", 0)
    return tuple(sorted(d.items()))


def _legal(p, t, l, w, ch):
    """Cost of a combination if its final state is acceptable, else None."""
    if len({i.slot for i in ch}) != len(ch):
        return None
    st = dict(p.stock)
    used = Counter()
    for i in ch:
        used[i.listing] += i.units
    if any(n > st.get(k, 1) for k, n in used.items()):
        return None
    weapons = set(p.weapon_slots).union(*(s.slots for s in p.weaponsets))
    weapons.update(i.slot for i in p.items if i.weapon)
    if any(i.slot in weapons and i.slot not in w.slots for i in ch):
        return None
    cost = t.cost + l.cost + w.cost + sum(i.cost for i in ch)
    if p.cap is not None and cost > p.cap:
        return None
    return None if _def(_tot(p, t, ch), l, ch) else cost


def _equipable(p, tree, equipped, item):
    # An item may not satisfy its own requirements. Negative rolls must
    # not disable any earlier item when the new one is equipped.
    after = equipped + (item,)
    for current in after:
        other = tuple(x for x in after if x is not current)
        stats = _tot(p, tree, other)
        if any(stats.get(k, 0) < v for k, v in current.requires):
            return False
    return True


def _stock_left(p, order):
    left = dict(p.stock)
    for i in p.items:
        left.setdefault(i.listing, 1)
    for i in order:
        left[i.listing] -= i.units
    return tuple(sorted(left.items()))


def _replay(p, t, l, w, order):
    """Equip in the given order from scratch; return logged steps or None."""
    eq, spend = (), t.cost + l.cost + w.cost
    steps = [Step(None, _def(_tot(p, t, eq), l, eq), spend, len(order))]
    for n, i in enumerate(order):
        if not _equipable(p, t, eq, i):
            return None
        eq, spend = eq + (i,), spend + i.cost
        steps.append(Step(i.id, _def(_tot(p, t, eq), l, eq), spend, len(order) - n - 1))
    return None if steps[-1].deficits else tuple(steps)


def verify(p: Problem, c: Completion) -> bool:
    """Recheck a completion against the problem with no state from the search."""
    pick = lambda xs, k: next((x for x in xs if x.id == k), None)
    ts, ls, ws = _alts(p)
    t, l, w = pick(ts, c.tree), pick(ls, c.loadout), pick(ws, c.weapon_set)
    its = tuple(pick(p.items, k) for k in c.items)
    if t is None or l is None or w is None or None in its:
        return False
    cost = _legal(p, t, l, w, its)
    steps = _replay(p, t, l, w, its)
    return (cost is not None and steps is not None and cost == c.cost and steps == c.steps
            and _stock_left(p, its) == c.stock_left)


def solve(p: Problem, limits: Limits = Limits(),
          revalidate: Optional[Callable[[Problem, Completion], bool]] = None) -> Result:
    ts, ls, ws = _alts(p)
    slots = {}
    for i in p.items:
        slots.setdefault(i.slot, []).append(i)
    opts = [(None, *v) for _, v in sorted(slots.items())]
    total = len(ts) * len(ls) * len(ws) * prod(len(o) for o in opts)
    combos = exp = 0
    hit, attempts, cands = "", [], []
    for t, l, w, *pick in product(ts, ls, ws, *opts):
        if combos >= limits.max_combos:
            hit = "combos"
            break
        combos += 1
        ch = tuple(i for i in pick if i)
        cost = _legal(p, t, l, w, ch)
        if cost is not None:
            cands.append((cost, t, l, w, ch))
    cands.sort(key=lambda x: x[0])

    def order(t, ch, label):
        dead = set()

        def go(eq, left):
            nonlocal exp
            if not left:
                return ()
            key = frozenset(i.id for i in eq)
            for i in left:
                if key | {i.id} in dead:
                    continue
                if exp >= limits.max_expansions:
                    raise _Stop
                exp += 1
                ok = _equipable(p, t, eq, i)
                attempts.append((label, i.id, ok))
                if ok:
                    r = go(eq + (i,), tuple(x for x in left if x is not i))
                    if r is not None:
                        return (i,) + r
            dead.add(key)
            return None

        return go((), ch)

    found, best, done, pruned = [], None, 0, 0
    try:
        for cost, t, l, w, ch in cands:
            if best is not None and cost > best:
                pruned = len(cands) - done
                break
            od = order(t, ch, (t.id, l.id, w.id, tuple(i.id for i in ch)))
            done += 1
            steps = None if od is None else _replay(p, t, l, w, od)
            if steps is None:
                continue
            c = Completion(cost, t.id, l.id, w.id, tuple(i.id for i in od), steps,
                           _stock_left(p, od))
            if verify(p, c) and (revalidate is None or revalidate(p, c)):
                found.append(c)
                best = cost
    except _Stop:
        hit = "expansions"
    status = "unresolved" if hit else ("solved" if found else "infeasible")
    return Result(status, tuple(found), combos, exp, total - combos + len(cands) - done - pruned,
                  hit, tuple(attempts), pruned)


def assemble(*, graph, budgets, original, passive_sets, passive_stats,
             worlds, inventory, effects, base, intrinsic, weaponsets, cap,
             max_swaps=None, currency="ex", refund_cost=0, weapon_slots=()):
    """Build the finite repair domain from #150, #152 and #153.

    passive_stats maps (node, choice) to observed stat deltas. effects
    maps every available physical entry to (stat deltas, enabled grants,
    weapon flag). Bind these projections to the selected catalog upstream.
    intrinsic gives available active instance IDs without equipment. Any
    other active, including an implicit grantor, must be supplied by gear.
    """
    from .passives import plan_swaps, replay

    trees, skills, gear = [], [], []
    for state in passive_sets:
        route = plan_swaps(graph, budgets, original, state, max_swaps=max_swaps)
        allocation = replay(graph, budgets, original, route)
        if allocation != state.state():
            raise ValueError("unreplayable route")
        stats = Counter()
        for key in allocation.items():
            stats.update(passive_stats[key])
        refunds = sum(op.kind == "refund" for op in route)
        trees.append(Tree(state.id, stats, refunds * Fraction(refund_cost)))
    intrinsic = set(intrinsic)
    for name, (world, requirements) in worlds.items():
        required = {g.active_instance_id for g in world.groups} - intrinsic
        needs = dict(requirements)
        for kind, key, amount in world.deficits:
            if kind == "spirit":
                continue  # compare total reservation against the rebuilt supply
            if kind not in {"sockets", "support_stock"}:
                raise ValueError("unrecognized loadout deficit")
            needs[f"{kind}:{key}"] = amount
        skills.append(Loadout(name, needs, tuple(sorted(required)), world.spirit,
                              Fraction(world.cost)))
    if not trees or not skills:
        raise ValueError("an empty domain is not an implicit legal option")
    for e in inventory.entries():
        if not e.owned and e.currency != currency:
            raise ValueError("unpriced currency conversion")
        stats, grants, weapon = effects[e.entry_id]
        # Pick a quantity per fungible offer, never a subset of numbered
        # copies. Different physical listings retain different identities.
        slot = e.slot if e.kind == "item" else f"upgrade:{e.entry_id}"
        count = 1 if e.kind == "item" else e.quantity
        for units in range(1, count + 1):
            identity = e.entry_id if e.kind == "item" else f"{slot}:{units}"
            delta = {k: v * units for k, v in stats.items()}
            gear.append(Item(identity, slot, Fraction(e.price or 0) * units, e.requirements,
                             tuple(grants), delta, weapon=weapon, listing=e.entry_id, units=units))
    return Problem(gear, trees, skills, weaponsets, base, Fraction(cap), inventory.stock,
                   weapon_slots)
