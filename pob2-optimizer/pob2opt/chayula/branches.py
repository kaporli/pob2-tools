"""Deterministic lazy branch space: tree x links x weapon x items x policy."""
import itertools
import math
import random
from dataclasses import dataclass


@dataclass(frozen=True)
class Branch:
    tree: str
    links: str
    weapon: str
    items: tuple
    policy: str


def _slots(problem):
    """Per slot option lists (None first, then ids sorted), slots sorted."""
    by = {}
    for it in problem.items:
        by.setdefault(it.slot, set()).add(it.id)
    return [(s, [None] + sorted(by[s], key=str)) for s in sorted(by, key=str)]


def size(problem, policy_ids):
    """Exact number of branches in the full product."""
    n = (len(problem.trees) * len(problem.loadouts) * len(problem.weaponsets)
         * len(set(policy_ids)))
    for _, opts in _slots(problem):
        n *= len(opts)
    return n


def branches(problem, policy_ids, seed, imported=None, anchors=(), charge=None):
    """Yield (origin, Branch), interleaving independent seed streams."""
    pol = list(dict.fromkeys(policy_ids))
    T = [t.id for t in problem.trees]
    L = [x.id for x in problem.loadouts]
    W = [w.id for w in problem.weaponsets]
    opts = [o for _, o in _slots(problem)]
    where = {i: k for k, o in enumerate(opts) for i in o if i is not None}
    radix = [len(T), len(L), len(W), len(pol)] + [len(o) for o in opts]
    total = size(problem, pol)

    def mk(t, l, w, chosen, p):
        ids = (i for i in chosen if i is not None)
        return Branch(t, l, w, tuple(sorted(ids, key=str)), p)

    def start():
        if not T:
            return
        for l, w, p in itertools.product(L, W, pol):
            yield "start", mk(T[0], l, w, (), p)

    def anchor(a):
        k = where[a]
        ch = [None] * len(opts)
        ch[k] = a
        for t, l, w, p in itertools.product(T, L, W, pol):
            yield "anchor:%s" % (a,), mk(t, l, w, ch, p)

    def repair(origin, b, keep):
        """Joint change of two slots at once, rest of the branch fixed."""
        cur = [None] * len(opts)
        extra = [i for i in b.items if i not in where]
        for i in b.items:
            if i in where:
                cur[where[i]] = i
        for x, y in itertools.combinations(range(len(opts)), 2):
            if x in keep or y in keep:
                continue
            for u, v in itertools.product(opts[x], opts[y]):
                if u == cur[x] or v == cur[y]:
                    continue
                ch = cur[:]
                ch[x], ch[y] = u, v
                yield origin, mk(b.tree, b.links, b.weapon, ch + extra,
                                 b.policy)

    def swap():
        """Whole-branch swaps: seeded bijection over the full product index."""
        if not total:
            return
        rng = random.Random(repr(seed))
        a = rng.randrange(1, total + 1)
        while math.gcd(a, total) != 1:
            a += 1
        b = rng.randrange(total)
        for i in range(total):
            x = (a * i + b) % total
            d = []
            for r in reversed(radix):
                x, m = divmod(x, r)
                d.append(m)
            d.reverse()
            chosen = [o[m] for o, m in zip(opts, d[4:])]
            yield "swap", mk(T[d[0]], L[d[1]], W[d[2]], chosen, pol[d[3]])

    streams = [start()]
    if imported is not None:
        if (imported.tree not in T or imported.links not in L or imported.weapon not in W
                or imported.policy not in pol or any(i not in where for i in imported.items)
                or len(set(where[i] for i in imported.items)) != len(imported.items)
                or tuple(sorted(imported.items)) != imported.items):
            raise ValueError("import outside domain")
        streams.append(iter([("import", imported)]))
        streams.append(repair("repair:import", imported, ()))
    for a in dict.fromkeys(anchors):
        if a in where and T and L and W and pol:
            ch = [None] * len(opts)
            ch[where[a]] = a
            base = mk(T[0], L[0], W[0], ch, pol[0])
            streams.append(anchor(a))
            streams.append(repair("repair:anchor:%s" % (a,), base,
                                  (where[a],)))
    if total:
        streams.append(repair("repair:start", mk(T[0], L[0], W[0], (), pol[0]), ()))
    streams.append(swap())

    return _interleave(streams, charge)


def _interleave(streams, charge):
    seen = set()
    while streams:
        for s in list(streams):
            for origin, b in s:
                if charge is not None:
                    charge()
                if b not in seen:
                    seen.add(b)
                    yield origin, b
                    break
            else:
                streams.remove(s)
