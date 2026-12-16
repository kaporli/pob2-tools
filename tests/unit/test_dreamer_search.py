"""Dreamer search: attribute repairs and joint gear combinations (pure, no engine)."""

from __future__ import annotations

import itertools

import pytest

from pob2opt.combat.dreamer_search import combinations, repairs, reassign, item_pools


def stats(s=0, d=0, i=0, rs=0, rd=0, ri=0):
    return {"Str": s, "Dex": d, "Int": i, "ReqStr": rs, "ReqDex": rd, "ReqInt": ri}


def brute_minimal(st, flexible):
    feasible = [
        (a, b) for a in range(flexible + 1) for b in range(flexible + 1 - a)
        if st["Str"] + 5 * a >= st["ReqStr"]
        and st["Int"] + 5 * b >= st["ReqInt"]
        and st["Dex"] - 5 * (a + b) >= st["ReqDex"]
    ]
    return sorted(p for p in feasible
                  if not any(q != p and q[0] <= p[0] and q[1] <= p[1] for q in feasible))


def test_met_requirements_give_zero_move():
    assert repairs(stats(100, 100, 100, 100, 100, 100), 0) == [(0, 0)]


def test_reassign_after_enabler_is_equipped():
    nodes = {i: "Dexterity" for i in range(5)}
    assert reassign(stats(12, 60, 46, 32, 32, 57), nodes) is None
    assert reassign(stats(29, 60, 46, 32, 32, 57), nodes) == {
        0: "Intelligence", 1: "Intelligence", 2: "Intelligence", 3: "Strength"}
    assert reassign(stats(44, 54, 61, 32, 32, 57), nodes) == {}
    assert reassign(stats(40, 20, 45, 35, 30, 40),
                    {3: "Intelligence", 7: "Strength"}) == {3: "Dexterity", 7: "Dexterity"}


def test_owned_alternatives_and_different_prices_for_same_unique():
    raw = "Rarity: Unique\nEnfolding Dawn\nPilgrim Vestments"
    pools, raws = item_pools({"Body Armour": [{"raw": raw, "cost": 0},
                                             {"raw": raw, "cost": 4, "id": "other roll"}]})
    assert raws["Body Armour", "other roll"] == raw
    assert len(list(combinations(pools, 0))) == 2
    assert len(list(combinations(pools, 4))) == 3
    with pytest.raises(ValueError):
        item_pools({"Body Armour": [raw, raw]})


def test_rounds_shortfall_up_to_whole_nodes():
    assert repairs(stats(s=10, d=50, i=10, rs=21, ri=15), 10) == [(3, 1)]


def test_extreme_shortfall_allowed_with_enough_nodes():
    assert repairs(stats(s=0, d=400, rs=300), 60) == [(60, 0)]
    assert repairs(stats(s=0, d=400, rs=300), 59) == []


def test_dex_requirement_limits_moves():
    assert repairs(stats(s=0, d=50, rs=10, rd=45), 5) == []
    assert repairs(stats(s=0, d=50, rs=10, rd=40), 5) == [(2, 0)]


def test_dex_deficit_cannot_be_repaired():
    assert repairs(stats(d=10, rd=11), 20) == []


def test_matches_brute_force():
    for values in itertools.product((0, 7, 20), (0, 25, 60), (0, 12), (0, 9, 30),
                                    (0, 20, 55), (0, 14)):
        st = stats(*values)
        for flexible in (0, 1, 3, 8):
            assert repairs(st, flexible) == brute_minimal(st, flexible), (st, flexible)


@pytest.mark.parametrize("bad, flexible, exc", [
    ({"Str": 1}, 0, KeyError),
    (stats(s=1.5), 0, TypeError),
    (stats(s=True), 0, TypeError),
    (stats(), -1, ValueError),
    (stats(), 1.0, TypeError),
])
def test_repairs_validation(bad, flexible, exc):
    with pytest.raises(exc):
        repairs(bad, flexible)


POOLS = {
    "ring": {"owned": 0, "b": 5, "a": 5},
    "amulet": {"owned": 0, "dreamer": 10},
}


def test_enumerates_all_within_budget_in_order():
    assert list(combinations(POOLS, 10)) == [
        {"amulet": "owned", "ring": "owned"},
        {"amulet": "owned", "ring": "a"},
        {"amulet": "owned", "ring": "b"},
        {"amulet": "dreamer", "ring": "owned"},
    ]


def test_matches_brute_force_product():
    pools = {"x": {"owned": 0, "p": 3, "q": 7}, "y": {"owned": 0, "r": 2, "s": 6},
             "z": {"owned": 0, "t": 4}}
    for budget in range(0, 20):
        got = list(combinations(pools, budget))
        want = [dict(zip("xyz", ids)) for ids in itertools.product(*(pools[k] for k in "xyz"))
                if sum(pools[k][c] for k, c in zip("xyz", ids)) <= budget]
        assert sorted(map(sorted, map(dict.items, got))) == sorted(map(sorted, map(dict.items, want)))
        assert len(got) == len(want)


def test_anchor_locks_slot_and_counts_cost():
    got = list(combinations(POOLS, 14, anchors={"amulet": "dreamer"}))
    assert got == [{"amulet": "dreamer", "ring": "owned"}]
    assert list(combinations(POOLS, 9, anchors={"amulet": "dreamer"})) == []


def test_empty_pools_yield_single_empty_pick():
    assert list(combinations({}, 0)) == [{}]


@pytest.mark.parametrize("pools, budget, anchors, exc", [
    ({"ring": {}}, 0, None, ValueError),
    ({"ring": {"a": -1}}, 0, None, ValueError),
    ({"ring": {"a": 1.0}}, 0, None, TypeError),
    ({"ring": {1: 1}}, 0, None, TypeError),
    ({"ring": {"owned": 3}}, 5, None, ValueError),
    (POOLS, -1, None, ValueError),
    (POOLS, True, None, TypeError),
    (POOLS, 5, {"belt": "x"}, KeyError),
    (POOLS, 5, {"ring": "zzz"}, KeyError),
])
def test_combinations_validation_is_eager(pools, budget, anchors, exc):
    with pytest.raises(exc):
        combinations(pools, budget, anchors)
