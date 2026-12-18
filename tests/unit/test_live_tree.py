import itertools

import pytest

from pob2opt.chayula.live_tree import swaps


def _components(nodes, edges):
    parent = {n: n for n in nodes}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for a, b in edges:
        if a in parent and b in parent:
            parent[find(a)] = find(b)
    return find


def _rooted(nodes, roots, edges):
    find = _components(nodes, edges)
    rr = {find(r) for r in roots}
    return all(find(n) in rr for n in nodes)


def oracle(alloc, roots, edges, removable, additions):
    out = set()
    for r in alloc - roots:
        if r not in removable:
            continue
        rest = alloc - {r}
        if not _rooted(rest, roots, edges):
            continue
        for a in additions - alloc:
            if any((a, n) in edges or (n, a) in edges for n in rest):
                out.add((r, a))
    return sorted(out)


def _subsets(items):
    items = list(items)
    for k in range(len(items) + 1):
        for c in itertools.combinations(items, k):
            yield set(c)


def test_exhaustive_four_node_graphs():
    nodes = range(4)
    pairs = list(itertools.combinations(nodes, 2))
    masks = [set(nodes), set(), {1, 2}, {0, 3}]
    checked = 0
    for edge_set in _subsets(pairs):
        edges = {tuple(e) for e in edge_set}
        as_list = sorted(edges)
        for alloc in _subsets(nodes):
            for roots in _subsets(alloc):
                if not roots:
                    continue
                if not _rooted(alloc, roots, edges):
                    with pytest.raises(ValueError):
                        swaps(alloc, roots, as_list, set(nodes), set(nodes))
                    continue
                for rem in masks:
                    for add in masks:
                        got = swaps(alloc, roots, as_list, rem, add)
                        assert got == oracle(alloc, roots, edges, rem, add)
                        checked += 1
    assert checked > 10000


def test_path_example():
    edges = [(0, 1), (1, 2), (2, 3), (1, 3)]
    got = swaps({0, 1, 2}, {0}, edges, {1, 2}, {3})
    # 1 is an articulation point; 2 can go, 3 touches 1.
    assert got == [(2, 3)]


def test_added_needs_remaining_neighbour():
    edges = [(0, 1), (1, 2)]
    assert swaps({0, 1, 2}, {0}, edges, {2}, {3}) == []
    assert swaps({0, 1}, {0}, [(0, 1), (1, 3)], {1}, {3}) == []


def test_output_sorted_unique():
    edges = [(0, 1), (0, 2), (0, 3), (0, 4)]
    got = swaps([0, 1, 2], [0], edges + edges, [2, 1], [4, 3, 3])
    assert got == sorted(set(got))
    assert got == [(1, 3), (1, 4), (2, 3), (2, 4)]


def test_roots_never_removed_and_must_be_removable():
    edges = [(0, 1)]
    assert swaps({0, 1}, {0}, edges, {0}, {2}) == []
    assert swaps({0, 1}, {0, 1}, edges, {0, 1}, {0, 1, 2}) == []


def test_self_loops_and_edge_forms_ignored():
    got = swaps({0, 1}, {0}, [[0, 0], [1, 0], (1, 2), (2, 2)], {1}, {2})
    assert got == []
    got = swaps({0, 1}, {0}, [[0, 1], [0, 2]], {1}, {2})
    assert got == [(1, 2)]


@pytest.mark.parametrize("bad", [True, "1", 1.0, None])
def test_non_int_rejected(bad):
    with pytest.raises(TypeError):
        swaps({0, bad}, {0}, [], set(), set())
    with pytest.raises(TypeError):
        swaps({0}, {0}, [(0, bad)], set(), set())
    with pytest.raises(TypeError):
        swaps({0}, {0}, [], {bad}, set())
    with pytest.raises(TypeError):
        swaps({0}, {0}, [], set(), {bad})


def test_input_validation():
    with pytest.raises(ValueError):
        swaps({0}, set(), [], set(), set())
    with pytest.raises(ValueError):
        swaps({0}, {1}, [], set(), set())
    with pytest.raises(ValueError):
        swaps({0, 1}, {0}, [], {1}, set())


def test_inputs_not_mutated():
    alloc, roots, rem, add = {0, 1, 2}, {0}, {1, 2}, {3}
    swaps(alloc, roots, [(0, 1), (1, 2), (2, 3)], rem, add)
    assert (alloc, roots, rem, add) == ({0, 1, 2}, {0}, {1, 2}, {3})
