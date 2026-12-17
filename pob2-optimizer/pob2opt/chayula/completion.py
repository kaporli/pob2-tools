"""Complete one exact branch: find a legal equip order for its items and verify it."""
from __future__ import annotations

from collections import Counter

from .repair import (Completion, _alts, _def, _equipable, _legal, _replay,
                     _stock_left, _tot, verify)


class _Budget(Exception):
    pass


def _why(p, t, l, w, ch):
    """Name the first final-state rule that rejects the chosen combination."""
    slots = Counter(i.slot for i in ch)
    if any(n > 1 for n in slots.values()):
        return "slot conflict: " + ",".join(sorted(s for s, n in slots.items() if n > 1))
    used, st = Counter(), dict(p.stock)
    for i in ch:
        used[i.listing] += i.units
    short = sorted(k for k, n in used.items() if n > st.get(k, 1))
    if short:
        return "stock deficit: " + ",".join(short)
    weapons = set(p.weapon_slots).union(*(s.slots for s in p.weaponsets))
    weapons.update(i.slot for i in p.items if i.weapon)
    off = sorted(i.id for i in ch if i.slot in weapons and i.slot not in w.slots)
    if off:
        return "inactive weapon slot: " + ",".join(off)
    cost = t.cost + l.cost + w.cost + sum(i.cost for i in ch)
    if p.cap is not None and cost > p.cap:
        return f"cap exceeded: {cost} > {p.cap}"
    return "unmet demands: " + ",".join(f"{k}={v}" for k, v in _def(_tot(p, t, ch), l, ch))


def complete(problem, branch, limit=500):
    """Return (completion or None, reason, attempts) for exactly this branch.

    branch.links names the loadout. Only the branch's own items are ordered.
    """
    p = problem
    ts, ls, ws = _alts(p)
    chosen = []
    for kind, xs, key in (("tree", ts, branch.tree), ("links", ls, branch.links),
                          ("weapon", ws, branch.weapon)):
        x = next((a for a in xs if a.id == key), None)
        if x is None:
            return None, f"unknown {kind}: {key}", 0
        chosen.append(x)
    t, l, w = chosen
    ids = tuple(branch.items)
    if len(set(ids)) != len(ids):
        return None, "duplicate item ids", 0
    by = {i.id: i for i in p.items}
    missing = sorted(k for k in ids if k not in by)
    if missing:
        return None, "unknown item: " + ",".join(missing), 0
    ch = tuple(by[k] for k in sorted(ids))
    if _legal(p, t, l, w, ch) is None:
        return None, _why(p, t, l, w, ch), 0

    dead, stuck, n = set(), [-1, ()], 0

    def go(eq, left):
        nonlocal n
        if not left:
            return ()
        key = frozenset(i.id for i in eq)
        if key in dead:
            return None
        for i in left:
            if n >= limit:
                raise _Budget
            n += 1
            if _equipable(p, t, eq, i):
                r = go(eq + (i,), tuple(x for x in left if x is not i))
                if r is not None:
                    return (i,) + r
        dead.add(key)
        if len(eq) > stuck[0]:
            stuck[:] = [len(eq), tuple(i.id for i in left)]
        return None

    try:
        order = go((), ch)
    except _Budget:
        return None, "budget", n
    if order is None:
        return None, "requirement unmet, no legal equip order: " + ",".join(stuck[1]), n
    steps = _replay(p, t, l, w, order)
    if steps is None:
        return None, "replay rejected the order", n
    c = Completion(_legal(p, t, l, w, order), t.id, l.id, w.id,
                   tuple(i.id for i in order), steps, _stock_left(p, order))
    if not verify(p, c):
        return None, "verify failed", n
    return c, "ok", n
