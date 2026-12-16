"""Bounded joint repair search for build-around gear and attribute passives.

Each combination is already measured by PoB: attribute totals (gear included)
and requirement totals. Some passives currently give +5 Dex and can be moved
to +5 Str or +5 Int. ``repairs`` lists the inclusion-minimal moves that meet
every requirement. ``combinations`` enumerates joint gear picks under a cost
budget. Gear is never prefiltered by stats or legality: a deficient item is
kept, and ``repairs`` decides whether the passives can cover it.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping

NODE_VALUE = 5
STAT_KEYS = ("Str", "Dex", "Int", "ReqStr", "ReqDex", "ReqInt")
ATTRS = {"Dex": "Dexterity", "Int": "Intelligence", "Str": "Strength"}


def reassign(stats, nodes):
    """Find a minimum-edit assignment of interchangeable +5 nodes, in any direction.

    Apply only to the assembled build. PoB must recheck the result for non-additive
    attribute modifiers. Return None if the additive model cannot cover the deficit.
    """
    donors, needs = [], []
    for key, name in ATTRS.items():
        surplus = stats[key] - stats["Req" + key]
        if surplus < 0:
            needs.extend([name] * _nodes_for(-surplus))
        else:
            candidates = sorted(n for n, attr in nodes.items() if attr == name)
            donors.extend(candidates[:surplus // NODE_VALUE])
    return dict(zip(donors, needs)) if len(donors) >= len(needs) else None


def item_pools(items):
    """Allow owned alternatives, distinct rolls and prices in one currency unit."""
    pools, raws = {}, {}
    for slot, candidates in items.items():
        pool = pools[slot] = {"owned": 0}
        for entry in candidates:
            spec = {"raw": entry} if isinstance(entry, str) else entry
            raw = spec["raw"]
            name = spec.get("id", raw.splitlines()[1])
            if name in pool:
                raise ValueError(f"Duplicate candidate name in {slot}: {name}")
            pool[name] = spec.get("cost", 1)
            raws[slot, name] = raw
    _validate_pools(pools)
    return pools, raws


def _check_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError(f"{name} must be an int, got {value!r}")
    return value


def _nodes_for(shortfall: int) -> int:
    """Nodes of NODE_VALUE needed to cover a shortfall (0 if none)."""
    return max(0, -(-shortfall // NODE_VALUE))


def repairs(stats: Mapping[str, int], flexible: int) -> list[tuple[int, int]]:
    """Inclusion-minimal (to_str, to_int) moves of flexible Dex nodes.

    A move (s, i) is feasible when s + i <= flexible and, after it,
    Str + 5s >= ReqStr, Int + 5i >= ReqInt and Dex - 5(s + i) >= ReqDex.
    Returns [(0, 0)] if requirements are already met and [] if no move works.
    """
    if not isinstance(stats, Mapping):
        raise TypeError("stats must be a mapping")
    missing = [key for key in STAT_KEYS if key not in stats]
    if missing:
        raise KeyError(f"stats missing {missing}")
    values = {key: _check_int(key, stats[key]) for key in STAT_KEYS}
    if _check_int("flexible", flexible) < 0:
        raise ValueError("flexible must be >= 0")

    # Str and Int only rise with their own counter, Dex only falls with the
    # total, so the feasible set is a box minus an upper diagonal. Its only
    # minimal point is the smallest counter pair, if that pair fits.
    to_str = _nodes_for(values["ReqStr"] - values["Str"])
    to_int = _nodes_for(values["ReqInt"] - values["Int"])
    moved = to_str + to_int
    if moved > flexible:
        return []
    if values["Dex"] - NODE_VALUE * moved < values["ReqDex"]:
        return []
    return [(to_str, to_int)]


def _validate_pools(pools: Mapping[str, Mapping[str, int]]) -> None:
    if not isinstance(pools, Mapping):
        raise TypeError("pools must be a mapping")
    for slot, pool in pools.items():
        if not isinstance(slot, str):
            raise TypeError(f"slot must be a str, got {slot!r}")
        if not isinstance(pool, Mapping):
            raise TypeError(f"pool for {slot!r} must be a mapping")
        if not pool:
            raise ValueError(f"pool for {slot!r} must not be empty")
        for cid, cost in pool.items():
            if not isinstance(cid, str):
                raise TypeError(f"candidate id in {slot!r} must be a str, got {cid!r}")
            if _check_int(f"cost of {slot}/{cid}", cost) < 0:
                raise ValueError(f"cost of {slot}/{cid} must be >= 0")
        if "owned" in pool and pool["owned"] != 0:
            raise ValueError(f"'owned' in {slot!r} must cost 0")


def combinations(
    pools: Mapping[str, Mapping[str, int]],
    budget: int,
    anchors: Mapping[str, str] | None = None,
) -> Iterator[dict[str, str]]:
    """Yield every slot -> candidate pick whose total cost is <= budget.

    Anchored slots only take their anchored candidate; its cost still counts.
    Order is deterministic: slots sorted by name, candidates by (cost, id),
    picks in lexicographic order over that.
    """
    _validate_pools(pools)
    if _check_int("budget", budget) < 0:
        raise ValueError("budget must be >= 0")
    anchors = {} if anchors is None else anchors
    if not isinstance(anchors, Mapping):
        raise TypeError("anchors must be a mapping")
    for slot, cid in anchors.items():
        if slot not in pools:
            raise KeyError(f"anchor slot {slot!r} not in pools")
        if cid not in pools[slot]:
            raise KeyError(f"anchor {cid!r} not a candidate for {slot!r}")

    slots = sorted(pools)
    options = []
    for slot in slots:
        pool = pools[slot]
        ids = [anchors[slot]] if slot in anchors else list(pool)
        options.append(sorted(((pool[cid], cid) for cid in ids)))
    # Cheapest completion from each depth, for pruning.
    floor = [0] * (len(slots) + 1)
    for depth in range(len(slots) - 1, -1, -1):
        floor[depth] = floor[depth + 1] + options[depth][0][0]
    picks: list[str] = []

    def walk(depth: int, spent: int) -> Iterator[dict[str, str]]:
        if depth == len(slots):
            yield dict(zip(slots, picks))
            return
        for cost, cid in options[depth]:
            if spent + cost + floor[depth + 1] > budget:
                break  # candidates are sorted by cost
            picks.append(cid)
            yield from walk(depth + 1, spent + cost)
            picks.pop()

    # Validation above runs eagerly; only the walk is lazy.
    return walk(0, 0) if floor[0] <= budget else iter(())
