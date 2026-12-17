"""Independent subset and shortest-route oracles for synthetic graphs."""
from __future__ import annotations

import random
from collections import Counter, defaultdict, deque
from itertools import combinations, product
from types import SimpleNamespace

import pytest

from pob2opt.chayula import passives
from pob2opt.chayula import passives as P


# --------------------------------------------------------------------------
# helpers and independent oracle
# --------------------------------------------------------------------------

class Case:
    def __init__(self, edges, roots=("R",), spec=None, extra=()):
        spec = spec or {}
        ids = {x for e in edges for x in e} | set(roots) | set(extra)
        self.edges = list(edges)
        self.roots = tuple(roots)
        self.g = P.PassiveGraph(
            [P.PassiveNode(i, **spec.get(i, {})) for i in sorted(ids)],
            self.edges,
            roots,
        )


def o_connected(case, subset):
    nb = defaultdict(set)
    for a, b in case.edges:
        if a != b:
            nb[a].add(b)
            nb[b].add(a)
    seen = set(case.roots)
    stack = list(seen)
    while stack:
        for m in nb[stack.pop()]:
            if m in subset and m not in seen:
                seen.add(m)
                stack.append(m)
    return set(subset) <= seen


def o_within(case, budgets, subset):
    used = Counter()
    for i in subset:
        nd = case.g.nodes[i]
        used[nd.point_type] += nd.cost
    return all(v <= budgets.get(t, 0) for t, v in used.items())


def is_legal(case, budgets, state):
    return o_within(case, budgets, state) and o_connected(case, set(state))


def oracle_sets(case, budgets):
    g = case.g
    free = sorted(set(g.nodes) - set(case.roots))
    locked = {i for i in free if g.nodes[i].locked}
    out = set()
    for r in range(len(free) + 1):
        for sub in combinations(free, r):
            s = set(sub)
            if not locked <= s:
                continue
            if not o_within(case, budgets, s) or not o_connected(case, s):
                continue
            opts = [[(i, c) for c in g.nodes[i].choices] for i in sub if g.nodes[i].choices]
            for pick in product(*opts):
                out.add((frozenset(s), frozenset(pick)))
    return out


def keys(sets):
    return [(frozenset(s.nodes), frozenset(s.choices)) for s in sets]


def assert_matches_oracle(case, budgets):
    got = P.enumerate_sets(case.g, budgets)
    k = keys(got)
    assert len(k) == len(set(k)), "duplicate sets"
    exp = oracle_sets(case, budgets)
    assert set(k) == exp, (
        f"missing={sorted(map(sorted, (a for a, _ in exp - set(k))))[:5]} "
        f"extra={sorted(map(sorted, (a for a, _ in set(k) - exp)))[:5]}"
    )
    for s in got:
        used = Counter()
        for n in s.nodes:
            used[case.g.nodes[n].point_type] += case.g.nodes[n].cost
        assert s.cost == tuple(sorted(used.items()))
        assert not set(s.nodes) & set(case.roots)
        assert s.nodes == tuple(sorted(s.nodes))
        assert s.choices == tuple(sorted(s.choices))
        assert s.refunds == 0
    return got


def find(sets, nodes, choices=()):
    for s in sets:
        if s.nodes == tuple(sorted(nodes)) and s.choices == tuple(sorted(choices)):
            return s
    raise AssertionError(f"set not generated: {nodes} {choices}")


def mk_base(*nodes, **choices):
    return {n: choices.get(n) for n in nodes}


# --------------------------------------------------------------------------
# topologies
# --------------------------------------------------------------------------

def path():
    return Case([("R", "a"), ("a", "b"), ("b", "c")])


def diamond():
    return Case([("R", "a"), ("a", "b"), ("a", "c"), ("b", "d"), ("c", "d")])


def diamond_two_entries():
    return Case([("R", "a"), ("R", "b"), ("a", "d"), ("b", "d")])


def cycle():
    return Case([("R", "a"), ("a", "b"), ("b", "c"), ("c", "d"), ("d", "R")])


def trunk():
    return Case([("R", "t"), ("t", "x"), ("t", "y"), ("t", "z"), ("x", "w")])


def disconnected():
    return Case([("R", "a"), ("a", "b"), ("x", "y")], extra=("z",))


def multi_root():
    return Case([("R1", "a"), ("R2", "b"), ("a", "b"), ("b", "c")], roots=("R1", "R2"))


def typed():
    spec = {"n": {"point_type": "notable"}, "k": {"point_type": "special"}}
    return Case(
        [("R", "a"), ("a", "n"), ("n", "s1"), ("n", "s2"), ("n", "s3"), ("s1", "k")],
        spec=spec,
    )


def costly():
    spec = {"a": {"cost": 2}, "c": {"cost": 3}}
    return Case([("R", "a"), ("a", "b"), ("a", "c"), ("b", "c")], spec=spec)


def locked_deep():
    return Case([("R", "a"), ("a", "b"), ("b", "c"), ("a", "d")], spec={"c": {"locked": True}})


def locked_near():
    return Case([("R", "a"), ("a", "b"), ("a", "c")], spec={"a": {"locked": True}})


def with_choices():
    spec = {"a": {"choices": ("x", "y")}, "c": {"choices": ("p", "q", "r")}}
    return Case([("R", "a"), ("a", "b"), ("a", "c")], spec=spec)


def choices_diamond_locked():
    spec = {"b": {"choices": ("x", "y")}, "d": {"locked": True, "choices": ("m", "n")}}
    return Case([("R", "a"), ("R", "c"), ("a", "b"), ("c", "b"), ("b", "d")], spec=spec)


CASES = {
    "path": path,
    "diamond": diamond,
    "diamond_two_entries": diamond_two_entries,
    "cycle": cycle,
    "trunk": trunk,
    "disconnected": disconnected,
    "multi_root": multi_root,
    "typed": typed,
    "costly": costly,
    "locked_deep": locked_deep,
    "locked_near": locked_near,
    "with_choices": with_choices,
    "choices_diamond_locked": choices_diamond_locked,
}

BUDGETS = [
    {},
    {"passive": 1},
    {"passive": 2},
    {"passive": 3},
    {"passive": 9},
    {"passive": 2, "notable": 1},
    {"passive": 9, "notable": 1, "special": 1},
    {"notable": 1, "special": 1},
    {"special": 2},
]


@pytest.mark.parametrize("budgets", BUDGETS, ids=lambda b: str(b))
@pytest.mark.parametrize("name", sorted(CASES))
def test_matches_subset_enumeration(name, budgets):
    assert_matches_oracle(CASES[name](), budgets)


# --------------------------------------------------------------------------
# hand-computed counts (fail if connectivity, budget or dedup guards go)
# --------------------------------------------------------------------------

def test_path_prefixes_are_all_stopping_points():
    sets = P.enumerate_sets(path().g, {"passive": 3})
    assert [s.nodes for s in sets] == [(), ("a",), ("a", "b"), ("a", "b", "c")]


def test_path_budget_caps_depth():
    sets = P.enumerate_sets(path().g, {"passive": 2})
    assert [s.nodes for s in sets] == [(), ("a",), ("a", "b")]


def test_regression_diamond_alternate_routes_collapse():
    sets = P.enumerate_sets(diamond_two_entries().g, {"passive": 3})
    assert len(sets) == 7
    assert len({s.nodes for s in sets}) == 7
    assert ("d",) not in {s.nodes for s in sets}
    assert {s.nodes for s in sets} >= {("a", "d"), ("b", "d"), ("a", "b", "d")}


def test_regression_cycle_counts_each_set_once():
    got = P.enumerate_sets(cycle().g, {"passive": 4})
    # Four nodes between roots. A proper subset has one nonempty
    # contiguous missing interval (10 options). Also count the full set.
    assert len(got) == len(set(keys(got))) == 11


def test_trunk_shares_prefix():
    sets = P.enumerate_sets(trunk().g, {"passive": 3})
    names = {s.nodes for s in sets}
    assert ("t", "x", "y") in names and ("t", "w", "x") in names
    assert ("x",) not in names and ("t", "w") not in names
    assert len(sets) == len(names)


def test_disconnected_component_never_appears():
    sets = P.enumerate_sets(disconnected().g, {"passive": 9})
    used = {n for s in sets for n in s.nodes}
    assert used == {"a", "b"}


def test_zero_budget_returns_only_empty_set():
    sets = P.enumerate_sets(path().g, {})
    assert len(sets) == 1 and sets[0].nodes == () and sets[0].cost == ()


def test_missing_point_type_counts_as_zero():
    assert [s.nodes for s in P.enumerate_sets(path().g, {"special": 5})] == [()]


def test_point_types_budgeted_independently():
    sets = P.enumerate_sets(typed().g, {"passive": 9, "notable": 0, "special": 9})
    assert all("n" not in s.nodes for s in sets)
    sets = P.enumerate_sets(typed().g, {"passive": 1, "notable": 1})
    assert find(sets, ("a", "n"))
    assert all("s1" not in s.nodes for s in sets)


def test_stop_before_expensive_node_and_take_it():
    case = typed()
    sets = assert_matches_oracle(case, {"passive": 4, "notable": 1, "special": 1})
    assert find(sets, ("a",))
    assert find(sets, ("a", "n"))
    assert find(sets, ("a", "n", "s1", "s2", "s3"))
    assert find(sets, ("a", "n", "s1", "k"))
    assert all("k" not in s.nodes or "s1" in s.nodes for s in sets)


def test_costs_are_multi_point():
    sets = P.enumerate_sets(costly().g, {"passive": 5})
    s = find(sets, ("a", "c"))
    assert s.cost == (("passive", 5),)
    assert all(dict(x.cost).get("passive", 0) <= 5 for x in sets)
    assert not any("c" in x.nodes and "a" not in x.nodes and "b" not in x.nodes for x in sets)


def test_locked_nodes_forced_and_costed():
    sets = P.enumerate_sets(locked_deep().g, {"passive": 3})
    assert {s.nodes for s in sets} == {("a", "b", "c")}
    assert dict(sets[0].cost) == {"passive": 3}
    assert P.enumerate_sets(locked_deep().g, {"passive": 2}) == []
    four = {s.nodes for s in P.enumerate_sets(locked_deep().g, {"passive": 4})}
    assert four == {("a", "b", "c"), ("a", "b", "c", "d")}


def test_locked_adjacent_to_root_excludes_empty_set():
    sets = P.enumerate_sets(locked_near().g, {"passive": 2})
    assert {s.nodes for s in sets} == {("a",), ("a", "b"), ("a", "c")}
    assert P.enumerate_sets(locked_near().g, {}) == []


def test_attribute_choices_survive_as_separate_sets():
    g = Case([("R", "a")], spec={"a": {"choices": ("x", "y")}}).g
    sets = P.enumerate_sets(g, {"passive": 1})
    assert [(s.nodes, s.choices) for s in sets] == [
        ((), ()),
        (("a",), (("a", "x"),)),
        (("a",), (("a", "y"),)),
    ]
    assert len({s.id for s in sets}) == 3


def test_choices_multiply_across_nodes():
    sets = P.enumerate_sets(with_choices().g, {"passive": 3})
    both = [s for s in sets if s.nodes == ("a", "c")]
    assert len(both) == 2 * 3
    assert len({s.choices for s in both}) == 6


def test_duplicate_and_reversed_edges_collapse():
    a = Case([("R", "a"), ("a", "b")])
    b = Case([("R", "a"), ("a", "R"), ("b", "a"), ("a", "b"), ("a", "a")])
    assert keys(P.enumerate_sets(a.g, {"passive": 2})) == keys(P.enumerate_sets(b.g, {"passive": 2}))


def test_output_sorted_and_deterministic():
    g = diamond().g
    one = P.enumerate_sets(g, {"passive": 4})
    two = P.enumerate_sets(g, {"passive": 4})
    assert one == two
    assert one == sorted(one, key=lambda s: (s.nodes, s.choices))


def test_budget_mapping_not_mutated():
    b = {"passive": 2}
    P.enumerate_sets(path().g, b)
    assert b == {"passive": 2}


# --------------------------------------------------------------------------
# ids
# --------------------------------------------------------------------------

def test_ids_unique_stable_and_independent_of_construction_order():
    case = choices_diamond_locked()
    b = {"passive": 9}
    ids = [s.id for s in P.enumerate_sets(case.g, b)]
    assert all(isinstance(i, str) and i for i in ids)
    assert len(ids) == len(set(ids))
    rev = P.PassiveGraph(
        list(reversed(list(case.g.nodes.values()))), list(reversed(case.edges)), case.roots
    )
    assert [s.id for s in P.enumerate_sets(rev, b)] == ids


def test_id_ignores_base_and_swap_count():
    g = path().g
    plain = {s.nodes: s.id for s in P.enumerate_sets(g, {"passive": 3})}
    based = {s.nodes: s.id for s in P.enumerate_sets(g, {"passive": 3}, base=mk_base("a"))}
    assert plain == based


def test_names_do_not_matter():
    case = choices_diamond_locked()
    labels = ["Chaos", "Notable", "Small"]
    order = sorted(case.g.nodes)
    perm = {n: f"{labels[k % 3]}{k}" for k, n in enumerate(reversed(order))}
    spec = {
        perm[n]: {
            "point_type": nd.point_type,
            "cost": nd.cost,
            "locked": nd.locked,
            "choices": nd.choices,
        }
        for n, nd in case.g.nodes.items()
    }
    other = Case([(perm[a], perm[b]) for a, b in case.edges], [perm[r] for r in case.roots], spec)
    b = {"passive": 9}
    mapped = {
        (frozenset(perm[n] for n in ns), frozenset((perm[n], c) for n, c in cs))
        for ns, cs in keys(P.enumerate_sets(case.g, b))
    }
    assert mapped == set(keys(P.enumerate_sets(other.g, b)))


# --------------------------------------------------------------------------
# graph construction
# --------------------------------------------------------------------------

def test_graph_rejects_unknown_edge_endpoint_and_root():
    nodes = [P.PassiveNode("R"), P.PassiveNode("a")]
    with pytest.raises(ValueError):
        P.PassiveGraph(nodes, [("R", "zz")], ["R"])
    with pytest.raises(ValueError):
        P.PassiveGraph(nodes, [("R", "a")], ["nope"])


def test_graph_adjacency_sorted_undirected_no_self_loops():
    g = Case([("R", "b"), ("R", "a"), ("a", "a")]).g
    assert g.adj["R"] == ("a", "b")
    assert g.adj["a"] == ("R",)


def test_locked_roots_are_not_reported_locked():
    g = P.PassiveGraph(
        [P.PassiveNode("R", locked=True), P.PassiveNode("a", locked=True)], [("R", "a")], ["R"]
    )
    assert g.locked == frozenset({"a"})


def test_plan_error_is_value_error():
    assert issubclass(P.PlanError, ValueError)
    assert P.Op("refund", "a").choice is None


# --------------------------------------------------------------------------
# randomized comparison with the oracle
# --------------------------------------------------------------------------

TYPES = ("passive", "special")


def random_case(seed):
    rnd = random.Random(seed)
    ids = [f"n{i}" for i in range(rnd.randint(2, 8))]
    roots = [f"r{i}" for i in range(rnd.randint(1, 2))]
    allids = ids + roots
    edges = [(a, b) for a, b in combinations(allids, 2) if rnd.random() < 0.32]
    spec = {}
    for i in ids:
        kw = {"point_type": rnd.choice(TYPES), "cost": rnd.randint(1, 2)}
        if rnd.random() < 0.12:
            kw["locked"] = True
        if rnd.random() < 0.2:
            kw["choices"] = tuple(f"c{k}" for k in range(rnd.randint(1, 3)))
        spec[i] = kw
    budgets = {"passive": rnd.randint(0, 6), "special": rnd.randint(0, 3)}
    return Case(edges, roots, spec, extra=allids), budgets, rnd


@pytest.mark.parametrize("seed", range(80))
def test_random_graphs_match_oracle(seed):
    case, budgets, _ = random_case(seed)
    assert_matches_oracle(case, budgets)


def distance_oracle(states, base):
    # Independent BFS on the complete graph of legal subsets and choices.
    # A single operation toggles one pair. Adjacent states cannot change a
    # choice in place because that changes two pairs.
    keys = {frozenset(s.state().items()): s.id for s in states}
    start = frozenset(base.items())
    steps = {start: 0}
    queue = deque([start])
    while queue:
        cur = queue.popleft()
        for other in keys:
            if other not in steps and len(cur ^ other) == 1:
                steps[other] = steps[cur] + 1
                queue.append(other)
    return {keys[k]: (v + len(base) - len(k)) // 2 for k, v in steps.items()}


@pytest.mark.parametrize("seed", range(40))
def test_random_swap_filter_matches_oracle(seed):
    case, budgets, rnd = random_case(seed + 1000)
    allsets = P.enumerate_sets(case.g, budgets)
    if not allsets:
        with pytest.raises(P.PlanError):
            P.enumerate_sets(case.g, budgets, base={})
        return
    base = rnd.choice(allsets).state()
    costs = distance_oracle(allsets, base)
    for limit in [None, 0, 1, 2, 3]:
        got = P.enumerate_sets(case.g, budgets, base=base, max_swaps=limit)
        assert {s.id: s.refunds for s in got} == {
            k: v for k, v in costs.items() if limit is None or v <= limit}


def test_swap_counts_hand_computed():
    g = Case([("R", "a"), ("a", "b"), ("a", "c")]).g
    base = mk_base("a", "b")
    allsets = P.enumerate_sets(g, {"passive": 2}, base=base)
    assert {s.nodes: s.refunds for s in allsets} == {
        (): 2, ("a",): 1, ("a", "b"): 0, ("a", "c"): 1,
    }
    kept = P.enumerate_sets(g, {"passive": 2}, base=base, max_swaps=1)
    assert {s.nodes for s in kept} == {("a",), ("a", "b"), ("a", "c")}


def test_choice_change_counts_as_swap():
    g = Case([("R", "a")], spec={"a": {"choices": ("x", "y")}}).g
    sets = P.enumerate_sets(g, {"passive": 1}, base={"a": "x"})
    assert {(s.choices, s.refunds) for s in sets if s.nodes == ("a",)} == {
        ((("a", "x"),), 0), ((("a", "y"),), 1),
    }


def test_max_swaps_without_base_keeps_everything():
    g = path().g
    assert P.enumerate_sets(g, {"passive": 3}, max_swaps=0) == P.enumerate_sets(g, {"passive": 3})


# --------------------------------------------------------------------------
# replay
# --------------------------------------------------------------------------

def trunk3():
    return Case([("R", "t"), ("t", "x"), ("t", "y")])


def test_replay_applies_legal_sequence_without_mutating_base():
    c = trunk3()
    base = {"t": None}
    out = P.replay(c.g, {"passive": 3}, base, [P.Op("allocate", "x"), P.Op("allocate", "y")])
    assert out == {"t": None, "x": None, "y": None}
    assert base == {"t": None}


def test_regression_replay_rejects_disconnected_allocation():
    with pytest.raises(P.PlanError):
        P.replay(trunk3().g, {"passive": 3}, {}, [P.Op("allocate", "x")])


def test_regression_replay_rejects_refund_that_strands_children():
    with pytest.raises(P.PlanError):
        P.replay(trunk3().g, {"passive": 3}, {"t": None, "x": None}, [P.Op("refund", "t")])


def test_regression_replay_rejects_over_budget():
    with pytest.raises(P.PlanError):
        P.replay(trunk3().g, {"passive": 1}, {}, [P.Op("allocate", "t"), P.Op("allocate", "x")])


def test_replay_budget_allows_refund_then_allocate():
    out = P.replay(
        trunk3().g, {"passive": 2}, {"t": None, "x": None},
        [P.Op("refund", "x"), P.Op("allocate", "y")],
    )
    assert out == {"t": None, "y": None}


@pytest.mark.parametrize(
    "base, op",
    [
        ({}, P.Op("refund", "t")),
        ({"t": None}, P.Op("allocate", "t")),
        ({}, P.Op("allocate", "R")),
        ({}, P.Op("refund", "R")),
        ({}, P.Op("allocate", "ghost")),
        ({"t": None}, P.Op("toggle", "t")),
    ],
)
def test_replay_rejects_bad_ops(base, op):
    with pytest.raises(P.PlanError):
        P.replay(trunk3().g, {"passive": 3}, base, [op])


def test_replay_never_refunds_locked():
    c = locked_near()
    with pytest.raises(P.PlanError):
        P.replay(c.g, {"passive": 3}, {"a": None, "b": None}, [P.Op("refund", "a")])


def test_replay_choice_rules():
    g = with_choices().g
    b = {"passive": 3}
    assert P.replay(g, b, {}, [P.Op("allocate", "a", "x")]) == {"a": "x"}
    for bad in (P.Op("allocate", "a"), P.Op("allocate", "a", "zzz")):
        with pytest.raises(P.PlanError):
            P.replay(g, b, {}, [bad])
    with pytest.raises(P.PlanError):
        P.replay(g, b, {"a": "x"}, [P.Op("allocate", "b", "x")])  # plain node, choice given
    out = P.replay(g, b, {"a": "x"}, [P.Op("refund", "a"), P.Op("allocate", "a", "y")])
    assert out == {"a": "y"}


def test_replay_accepts_generators():
    out = P.replay(trunk3().g, {"passive": 3}, {}, (o for o in [P.Op("allocate", "t")]))
    assert out == {"t": None}


# --------------------------------------------------------------------------
# plan_swaps
# --------------------------------------------------------------------------

def test_plan_identity_is_empty():
    g = path().g
    s = find(P.enumerate_sets(g, {"passive": 3}), ("a", "b"))
    assert P.plan_swaps(g, {"passive": 3}, mk_base("a", "b"), s) == []


def test_plan_leaf_swap_refunds_first_under_tight_budget():
    g = Case([("R", "a"), ("a", "b"), ("a", "c")]).g
    s = find(P.enumerate_sets(g, {"passive": 2}), ("a", "c"))
    ops = P.plan_swaps(g, {"passive": 2}, mk_base("a", "b"), s)
    assert ops == [P.Op("refund", "b"), P.Op("allocate", "c", None)]


def test_plan_allocates_first_when_refund_would_disconnect():
    c = Case([("R", "a"), ("a", "x"), ("R", "b"), ("b", "x")])
    s = find(P.enumerate_sets(c.g, {"passive": 3}), ("b", "x"))
    ops = P.plan_swaps(c.g, {"passive": 3}, mk_base("a", "x"), s)
    assert ops == [P.Op("allocate", "b", None), P.Op("refund", "a")]
    assert P.replay(c.g, {"passive": 3}, mk_base("a", "x"), ops) == s.state()


def test_plan_refunds_shared_node_when_required():
    # A legal order exists only by refunding and re-allocating shared node x.
    c = Case([("R", "a"), ("a", "x"), ("R", "b"), ("b", "x")])
    s = find(P.enumerate_sets(c.g, {"passive": 2}), ("b", "x"))
    with pytest.raises(P.PlanError):
        P.plan_swaps(c.g, {"passive": 2}, mk_base("a", "x"), s, max_swaps=1)
    ops = P.plan_swaps(c.g, {"passive": 2}, mk_base("a", "x"), s)
    assert [o.node for o in ops] == ["x", "a", "b", "x"]


def test_plan_choice_change_is_refund_then_allocate():
    g = Case([("R", "a")], spec={"a": {"choices": ("x", "y")}}).g
    s = find(P.enumerate_sets(g, {"passive": 1}), ("a",), (("a", "y"),))
    ops = P.plan_swaps(g, {"passive": 1}, {"a": "x"}, s)
    assert ops == [P.Op("refund", "a"), P.Op("allocate", "a", "y")]


def test_plan_does_not_mutate_base():
    g = Case([("R", "a"), ("a", "b"), ("a", "c")]).g
    base = mk_base("a", "b")
    s = find(P.enumerate_sets(g, {"passive": 2}), ("a", "c"))
    P.plan_swaps(g, {"passive": 2}, base, s)
    assert base == {"a": None, "b": None}


def test_plan_rejects_illegal_targets():
    g = path().g
    disc = P.PassiveSet("x", ("b",), (), (("passive", 1),))
    with pytest.raises(P.PlanError):
        P.plan_swaps(g, {"passive": 3}, {}, disc)
    over = P.PassiveSet("y", ("a", "b", "c"), (), (("passive", 3),))
    with pytest.raises(P.PlanError):
        P.plan_swaps(g, {"passive": 2}, {}, over)


def test_plan_never_refunds_locked():
    c = locked_near()
    sets = P.enumerate_sets(c.g, {"passive": 2})
    base = mk_base("a", "b")
    ops = P.plan_swaps(c.g, {"passive": 2}, base, find(sets, ("a", "c")))
    assert all(not (o.kind == "refund" and o.node == "a") for o in ops)
    empty = P.PassiveSet("e", (), (), ())
    with pytest.raises(P.PlanError):
        P.plan_swaps(c.g, {"passive": 2}, base, empty)


def test_regression_plan_target_must_contain_locked_nodes():
    # An empty operation list must not conceal a missing lock.
    c = locked_near()
    empty = P.PassiveSet("e", (), (), ())
    with pytest.raises(P.PlanError):
        P.plan_swaps(c.g, {"passive": 2}, {}, empty)


@pytest.mark.parametrize(
    "nodes, choices",
    [
        (("a",), (("a", "bogus"),)),  # choice not offered by the node
        (("a",), ()),  # variable node with no selection
        (("b",), (("b", "x"),)),  # choice on a plain node
    ],
)
def test_regression_plan_output_always_replays(nodes, choices):
    # Every successful plan must replay.
    g = with_choices().g
    nodes = ("a", "b") if nodes == ("b",) else nodes
    target = P.PassiveSet("h", nodes, choices, ())
    try:
        ops = P.plan_swaps(g, {"passive": 3}, {}, target)
    except P.PlanError:
        return
    assert P.replay(g, {"passive": 3}, {}, ops) == target.state()


# --------------------------------------------------------------------------
# plan_swaps vs independent reachability oracle
# --------------------------------------------------------------------------

def check_plan(case, budgets, base, target, ops):
    cur = dict(base)
    nref = nalloc = 0
    for op in ops:
        assert op.node not in case.roots
        if op.kind == "refund":
            assert op.node in cur and op.node not in case.g.locked
            del cur[op.node]
            nref += 1
        else:
            assert op.kind == "allocate" and op.node not in cur
            cur[op.node] = op.choice
            nalloc += 1
        assert is_legal(case, budgets, cur), f"illegal intermediate after {op}"
    tgt = target.state()
    assert cur == tgt
    assert nref == target.refunds
    assert nref >= sum(1 for n in base if n not in tgt or base[n] != tgt[n])
    assert nalloc >= sum(1 for n in tgt if n not in base or base[n] != tgt[n])


def test_random_plans_are_legal_and_errors_are_real():
    planned = nonempty = 0
    for seed in range(60):
        case, budgets, rnd = random_case(seed + 5000)
        allsets = P.enumerate_sets(case.g, budgets)
        if len(allsets) < 2:
            continue
        for _ in range(12):
            base = rnd.choice(allsets).state()
            targets = P.enumerate_sets(case.g, budgets, base=base)
            target = rnd.choice(targets)
            ops = P.plan_swaps(case.g, budgets, base, target)
            planned += 1
            nonempty += bool(ops)
            check_plan(case, budgets, base, target, ops)
            assert P.replay(case.g, budgets, base, ops) == target.state()
    assert planned > 50 and nonempty > 20


def test_exhaustive_plans_on_tight_diamond():
    case = Case([("R", "a"), ("R", "b"), ("a", "d"), ("b", "d"), ("d", "e")])
    budgets = {"passive": 3}
    sets = P.enumerate_sets(case.g, budgets)
    for src in sets:
        base = src.state()
        for tgt in P.enumerate_sets(case.g, budgets, base=base):
            ops = P.plan_swaps(case.g, budgets, base, tgt)
            check_plan(case, budgets, base, tgt, ops)


# --------------------------------------------------------------------------
# from_tables
# --------------------------------------------------------------------------

def meta(**kw):
    base = dict(
        type_key="type", src_key="source", dst_key="target",
        point_types={"root": "passive", "small": "passive", "notable": "notable"},
        roots=("R",),
        cost_key="cost",
        choices_key="choices",
        locked_key="locked",
    )
    base.update(kw)
    return P.TableMeta(**base)


def tables():
    return {
        "nodes": [
            {"id": "R", "type": "root", "cost": 1},
            {"id": "a", "type": "small", "cost": 1},
            {"id": "n", "type": "notable", "cost": 1, "choices": ["x", "y"]},
            {"id": "s", "type": "small", "cost": 2, "locked": True},
        ],
        "edges": [
            {"source": "R", "target": "a"},
            {"source": "a", "target": "n"},
            {"source": "n", "target": "s"},
        ],
    }


def test_from_tables_maps_fields():
    g = P.from_tables(tables(), meta())
    assert g.roots == frozenset({"R"})
    assert g.nodes["n"] == P.PassiveNode("n", "notable", 1, False, ("x", "y"))
    assert g.nodes["s"].cost == 2 and g.nodes["s"].locked
    assert g.adj["a"] == ("R", "n")
    assert g.locked == frozenset({"s"})


def test_from_tables_accepts_attribute_tables_and_root_key():
    t = tables()
    t["nodes"][0]["is_root"] = True
    ns = SimpleNamespace(nodes=t["nodes"], edges=t["edges"])
    g = P.from_tables(ns, meta(roots=(), root_key="is_root"))
    assert g.roots == frozenset({"R"})


def test_from_tables_ids_are_strings():
    t = {
        "nodes": [{"id": 0, "type": "root"}, {"id": 1, "type": "small"}],
        "edges": [{"source": 0, "target": 1}],
    }
    g = P.from_tables(t, meta(roots=("0",), cost_key=None))
    assert set(g.nodes) == {"0", "1"} and g.adj["0"] == ("1",)


def test_from_tables_graph_enumerates_like_hand_built():
    g = P.from_tables(tables(), meta())
    hand = Case(
        [("R", "a"), ("a", "n"), ("n", "s")],
        spec={
            "n": {"point_type": "notable", "choices": ("x", "y")},
            "s": {"cost": 2, "locked": True},
        },
    )
    b = {"passive": 3, "notable": 1}
    assert keys(P.enumerate_sets(g, b)) == keys(P.enumerate_sets(hand.g, b))
    assert len(P.enumerate_sets(g, b)) == 2


def test_from_tables_rejects_bad_rows():
    t = tables()
    t["nodes"][1]["type"] = "mystery"
    with pytest.raises(ValueError):
        P.from_tables(t, meta())
    t = tables()
    del t["nodes"][1]["id"]
    with pytest.raises(ValueError):
        P.from_tables(t, meta())
    t = tables()
    t["nodes"][1]["type"] = None
    with pytest.raises(ValueError):
        P.from_tables(t, meta())
    t = tables()
    del t["edges"][0]["target"]
    with pytest.raises(ValueError):
        P.from_tables(t, meta())
    t = tables()
    t["edges"].append({"source": "a", "target": "ghost"})
    with pytest.raises(ValueError):
        P.from_tables(t, meta())
    with pytest.raises(ValueError):
        P.from_tables(tables(), meta(roots=("nope",)))
