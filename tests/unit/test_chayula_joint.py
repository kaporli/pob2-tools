"""Exercise the actual graph, link, inventory and repair interfaces together."""
from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest

from pob2opt.chayula import inventory, links, loadouts, passives, repair as R


def problem(reserve=130, quantity=1, refund_cost=0):
    graph = passives.PassiveGraph(
        [passives.PassiveNode("start"), passives.PassiveNode("travel", choices=("int", "dex"))],
        [("start", "travel")], ["start"])
    budget = {"passive": 1}
    states = passives.enumerate_sets(graph, budget, base={})
    idx = links.build_index([links.Skill("active", "A", sockets=1)], [], [],
                            [links.CatalogPair("A", "S")])
    result = loadouts.enumerate_loadouts(
        idx, [loadouts.Group("g", (loadouts.Option("active", ("S",)),))],
        [loadouts.LocalSkill("active", "A", 1, reserve)], required=["active"], spirit_limit=30)
    (world,) = result.worlds
    assert ("support_stock", "S", 1) in world.deficits
    path = Path(__file__).parents[2] / "benchmarks/chayula/inputs/regression/inventory.json"
    import json
    raw = json.loads(path.read_bytes())
    raw["entries"][2]["quantity"] = quantity
    inv = inventory.build_inventory(inventory.load_snapshot(raw),
                                    league="SYN-153", declared_slots=["ring", "support", "upgrade"])
    # SYN-153 ring carries +15 Spirit and requires 120 Intelligence.
    effects = {"buy": ({"spirit": 15}, ["active"], False),
               "own": ({}, [], False), "cut": ({"support_stock:S": 1}, [], False),
               "slot": ({"sockets:active": 1}, [], False)}
    p = R.assemble(graph=graph, budgets=budget, original={"travel": "dex"}, passive_sets=states, refund_cost=refund_cost,
                   passive_stats={("travel", a): {a: 5} for a in ("int", "dex")},
                   worlds={"candidate": (world, {})}, inventory=inv, effects=effects,
                   base={"int": 115, "spirit": 115}, intrinsic=[], weaponsets=[], cap=5)
    return p, inv


def test_replayable_tree_enables_gear_and_separate_support_purchase():
    p, inv = problem()
    r = R.solve(p)
    assert r.status == "solved"
    (c,) = r.completions
    assert c.cost == Fraction(19, 4)
    assert dict(next(t for t in p.trees if t.id == c.tree).stats) == {"int": 5}
    assert set(c.items) == {"buy", "upgrade:cut:1"}
    assert not c.steps[-1].deficits and R.verify(p, c)
    assert not R.verify(p, replace(c, stock_left=()))
    ledger = inventory.settle(inv, {"buy": 1, "cut": 1}, {"ex": 5})
    assert dict(c.stock_left) == ledger.stock_after
    assert ledger.spend["ex"] == c.cost
    assert R.solve(problem(131)[0]).status == "infeasible"
    stripped = replace(p, items=tuple(i for i in p.items if i.id != "buy"))
    assert not R.verify(stripped, c) and R.solve(stripped).status == "infeasible"


def test_negative_roll_must_not_disable_equipped_enabler():
    first = R.Item("a", "head", requires={"str": 10}, grants=("g",))
    second = R.Item("b", "ring", attrs={"str": -1}, grants=("h",))
    p = R.Problem(items=[first, second], base={"str": 10},
                  loadouts=[R.Loadout("both", grants=("g", "h"))])
    assert R.solve(p).status == "infeasible"
    with pytest.raises(ValueError):
        replace(p, items=[first, first])


def test_combination_limit_never_proves_infeasibility():
    p, _ = problem()
    r = R.solve(p, R.Limits(max_combos=1))
    assert r.status == "unresolved" and r.remaining > 0 and not r.completions


def test_fungible_units_and_respec_charges():
    p, _ = problem(quantity=2)
    (c,) = R.solve(p).completions
    assert dict(c.stock_left)["cut"] == 1
    assert R.solve(problem(refund_cost=1)[0]).status == "infeasible"
    assert R.solve(problem(refund_cost=Fraction(1, 4))[0]).completions[0].cost == 5


def test_inactive_slots_cannot_supply_stats_even_without_item_flag():
    p = R.Problem(items=[R.Item("sh", "w2", attrs={"str": 10})],
                  loadouts=[R.Loadout("L", {"str": 10})],
                  weaponsets=[R.WeaponSet("A", ("w1",)), R.WeaponSet("B", ("w2",))])
    assert [c.weapon_set for c in R.solve(p).completions] == ["B"]
    assert R.solve(replace(p, weaponsets=p.weaponsets[:1], weapon_slots=("w1", "w2"))).status == "infeasible"
