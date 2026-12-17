from pathlib import Path
import json

import pytest

from pob2opt.chayula import passives as P


# Local subgraph of PoB 3d6df1a, tree 1_0. The anchor is an artificial
# free boundary for route testing, not a claim about a class start.
def dawn():
    path = Path(__file__).parents[2] / "benchmarks/chayula/inputs/regression/dawn-topology.json"
    frozen = json.loads(path.read_text())["node_ids"]
    shared, left, smalls, chaos = (
        list(map(str, frozen[k])) for k in ("shared", "lingering", "decay", "chaos"))
    right = smalls + ["14799"]
    export = json.loads(path.with_name("dawn-catalog.json").read_bytes())
    fixed = set(export["fixed"])
    edges = [dict(a=a, b=b) for a, b in export["edges"]]
    nodes = [dict(id=n, kind=kind, locked=n in fixed,
                  choices=["int", "dex", "str"] if n in shared else [])
             for n, kind in export["nodes"].items()]
    return dict(nodes=nodes, edges=edges), fixed, shared, left, right, chaos


def test_dawn_costs_stops_and_full_swap():
    tables, fixed, shared, left, right, chaos = dawn()
    graph = P.from_tables(tables, P.TableMeta({"small": "regular", "notable": "regular"}, roots=("24491",),
                          locked_key="locked", choices_key="choices"))
    budgets = {"regular": 38}
    assert len(fixed) == 26
    choices = {n: "int" if n == "8569" else "dex" for n in shared}
    # Enumerate just the flexible branches with the two paid entry points
    # already reachable. Inspect the requested historical attribute variant.
    flexible = set(shared + left + right + chaos)
    roots = {"61196", "6800"}
    sub = P.PassiveGraph([graph.nodes[n] for n in flexible | roots],
                         [(n, m) for n in flexible for m in graph.adj[n]], roots)
    states = {frozenset(s.nodes): s for s in P.enumerate_sets(sub, {"regular": 12})
              if dict(s.choices) == choices}
    a, b = frozenset(shared + left), frozenset(shared + right)
    assert [dict(states[k].cost)["regular"] for k in (a, b, a & b, a | b)] == [8, 8, 4, 12]
    assert frozenset(shared + left[:-1]) in states
    final = a | frozenset(right[:-1] + chaos)
    assert final in states
    base = dict.fromkeys(fixed | a | b) | choices
    target = P.PassiveSet("fixture", tuple(sorted(fixed | final)), tuple(choices.items()), ())
    ops = P.plan_swaps(graph, budgets, base, target, max_swaps=1)
    assert ops == [P.Op("refund", "14799"), P.Op("allocate", "32438")]
    assert len(base) == len(target.nodes) == 38
    assert P.replay(graph, budgets, base, ops) == target.state()
    reverse = P.PassiveSet("reverse", tuple(sorted(base)), tuple(choices.items()), ())
    back = P.plan_swaps(graph, budgets, target.state(), reverse, max_swaps=1)
    assert P.replay(graph, budgets, target.state(), back) == base
    with pytest.raises(P.PlanError):
        P.replay(graph, budgets, base, reversed(ops))
    with pytest.raises(P.PlanError):
        P.replay(graph, budgets, base, [P.Op("refund", shared[-1])])


def test_locked_destination_cannot_cross_without_spare_point():
    g = P.PassiveGraph([P.PassiveNode(n, locked=n == "x") for n in "Raxbc"],
                       [("R", n) for n in "abc"] + [(n, "x") for n in "abc"], ["R"])
    target = P.PassiveSet("target", ("b", "x"), (), ())
    with pytest.raises(P.PlanError):
        P.plan_swaps(g, {"passive": 2}, {"a": None, "x": None}, target)


def test_invalid_states_and_bounds():
    with pytest.raises(ValueError):
        P.PassiveGraph([P.PassiveNode("r")] * 2, [], ["r"])
    g = P.PassiveGraph([P.PassiveNode("r"), P.PassiveNode("a", choices=("x", "y"), locked=True)],
                       [("r", "a")], ["r"])
    for base in ({}, {"a": "z"}, {"r": None, "a": "x"}, {"a": "x", "other": None}):
        with pytest.raises(P.PlanError):
            P.replay(g, {"passive": 1}, base, [])
    assert len(P.enumerate_sets(g, {"passive": 1}, base={"a": "x"})) == 1
    with pytest.raises(P.PlanError):
        P.enumerate_sets(g, {"passive": -1})



def test_table_fields_cannot_silently_change_costs_or_choices():
    meta = P.TableMeta({"small": "regular"}, roots=("r",), cost_key="cost", choices_key="opts")
    for row in ({"id": "r", "kind": "small"},
                {"id": "r", "kind": "small", "cost": 1, "opts": "dex"}):
        with pytest.raises(ValueError):
            P.from_tables({"nodes": [row], "edges": []}, meta)
