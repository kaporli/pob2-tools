"""Connected single-node exchanges on an allocated node set. Structure only."""
from collections import defaultdict, deque


def _ints(name, values):
    out = set()
    for v in values:
        if type(v) is not int:
            raise TypeError(f"{name} must contain plain ints, got {v!r}")
        out.add(v)
    return out


def _reachable(start, nodes, adj):
    seen = set(start)
    queue = deque(seen)
    while queue:
        n = queue.popleft()
        for m in adj.get(n, ()):
            if m in nodes and m not in seen:
                seen.add(m)
                queue.append(m)
    return seen


def swaps(allocated, roots, edges, removable, additions):
    """Return a sorted list of unique (removed, added) tuples.

    removed: allocated, non-root, in removable; the rest stays connected to roots.
    added: in additions, not allocated, adjacent to a remaining node.
    """
    alloc = _ints("allocated", allocated)
    root_set = _ints("roots", roots)
    rem_ok = _ints("removable", removable)
    add_ok = _ints("additions", additions)
    if not root_set:
        raise ValueError("roots must not be empty")
    if not root_set <= alloc:
        raise ValueError("every root must be allocated")

    adj = defaultdict(set)
    for edge in edges:
        a, b = tuple(edge)
        _ints("edges", (a, b))
        if a != b:
            adj[a].add(b)
            adj[b].add(a)

    if _reachable(root_set, alloc, adj) != alloc:
        raise ValueError("allocated set is not connected to the roots")

    # Bounded candidate set: only new additions touching an allocated node.
    cand_nbrs = {}
    for n in alloc:
        for m in adj.get(n, ()):
            if m in add_ok and m not in alloc:
                cand_nbrs.setdefault(m, set()).add(n)

    result = set()
    for r in rem_ok & alloc - root_set:
        rest = alloc - {r}
        if _reachable(root_set, rest, adj) != rest:
            continue
        for a, nbrs in cand_nbrs.items():
            if nbrs - {r}:
                result.add((r, a))
    return sorted(result)
