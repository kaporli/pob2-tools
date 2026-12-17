"""Tests for pob2opt.chayula.repair. The oracle shares no code with the solver."""
import random
from itertools import permutations, product

import pytest

from pob2opt.chayula.repair import Grant, Item, Limits, Loadout, Problem, Tree, WeaponSet, solve, verify


def oracle(p):
    """Brute force over every full combination and every equip order: (min cost, winner set)."""
    stock = dict(p.stock)
    ts = list(p.trees) or [Tree("-")]
    ls = list(p.loadouts) or [Loadout("-")]
    ws = list(p.weaponsets) or [WeaponSet("-")]
    by = {}
    for i in p.items:
        by.setdefault(i.slot, [None]).append(i)
    best, wins = None, set()
    for t, l, w, *pick in product(ts, ls, ws, *by.values()):
        ch = [i for i in pick if i]

        def amt(k, eq):
            return (dict(p.base).get(k, 0) + dict(t.stats).get(k, 0)
                    + sum(dict(i.attrs).get(k, 0) + (i.spirit if k == "spirit" else 0) for i in eq))

        if any(sum(i.listing == k for i in ch) > stock.get(k, 1) for k in {i.listing for i in ch}):
            continue
        if any(i.weapon and i.slot not in w.slots for i in ch):
            continue
        cost = t.cost + l.cost + w.cost + sum(i.cost for i in ch)
        if p.cap is not None and cost > p.cap:
            continue
        gr = {g.id for i in ch for g in i.grants if g.enabled}
        if any(amt(k, ch) < v for k, v in l.demands) or amt("spirit", ch) < l.spirit or not set(l.grants) <= gr:
            continue
        if not any(all(amt(k, s[:n]) >= v for n, i in enumerate(s) for k, v in i.requires)
                   for s in permutations(ch)):
            continue
        if best is None or cost < best:
            best, wins = cost, set()
        if cost == best:
            wins.add((t.id, l.id, w.id, frozenset(i.id for i in ch)))
    return best, wins


def got(r):
    return {(c.tree, c.loadout, c.weapon_set, frozenset(c.items)) for c in r.completions}


def gen(rng):
    its = []
    for n in range(rng.randint(1, 4)):
        wp = rng.random() < 0.3
        req = rng.choice([0, 0, 3, 5])
        its.append(Item(
            f"i{n}", rng.choice(["w1", "w2"]) if wp else rng.choice(["a", "b", "c"]), rng.randint(0, 5),
            requires={"str": req} if req else {}, attrs={"str": rng.randint(0, 6)},
            grants=rng.choice([(), ("g",), (Grant("g", False),)]), spirit=rng.choice([0, 0, 50]),
            weapon=wp, listing=rng.choice(["", "L"])))
    sets = [WeaponSet("s0", ("w1",), rng.randint(0, 2)), WeaponSet("s1", ("w1", "w2"), rng.randint(0, 2))]
    return Problem(
        items=its, trees=[Tree(f"t{n}", {"str": rng.randint(0, 4)}, rng.randint(0, 4)) for n in range(rng.randint(0, 2))],
        loadouts=[Loadout("l0", {"str": rng.randint(0, 12)}, rng.choice([(), ("g",)]),
                          rng.choice([0, 50, 80]), rng.randint(0, 3))],
        weaponsets=sets[:rng.randint(0, 2)], base={"str": rng.randint(0, 3), "spirit": rng.choice([0, 30])},
        cap=rng.choice([None, None, 8]), stock={"L": rng.randint(1, 2)})


@pytest.mark.parametrize("seed", range(150))
def test_matches_oracle(seed):
    p = gen(random.Random(seed))
    best, wins = oracle(p)
    r = solve(p)
    assert r.status == ("solved" if wins else "infeasible")
    assert got(r) == wins
    assert all(c.cost == best and verify(p, c) for c in r.completions)


def summary(r):
    return r.status, [(c.cost, c.tree, set(c.items)) for c in r.completions]


def test_plus_12_strength_mixed_gear_and_passives():
    p = Problem(items=[Item("a1", "amulet", 3, attrs={"str": 4}), Item("h1", "helm", 2, attrs={"str": 3}),
                       Item("r1", "ring", 8, attrs={"str": 7})],
                trees=[Tree("A", {"str": 5}, 4), Tree("B", {"str": 8}, 9)], loadouts=[Loadout("L", {"str": 12})])
    assert summary(solve(p)) == ("solved", [(9, "A", {"a1", "h1"})])


def synergy(first_slot="a", second_slot="b"):
    return Problem(
        items=[Item("x", second_slot, 2, attrs={"dex": 10}),
               Item("y", first_slot, 3, requires={"dex": 10}, grants=("blast",)),
               Item("y2", first_slot, 50, grants=("blast",)), Item("h0", second_slot, 0)],
        loadouts=[Loadout("L", grants=("blast",))])


def test_two_swap_synergy():
    r = solve(synergy())
    assert summary(r) == ("solved", [(5, "-", {"x", "y"})])
    assert r.completions[0].items == ("x", "y")


def test_extreme_repair_logs_steps():
    p = Problem(items=[Item(f"i{n}", f"s{n}", 1, attrs={"str": 20}) for n in range(5)],
                loadouts=[Loadout("L", {"str": 100})])
    r = solve(p)
    assert summary(r)[0] == "solved" and len(r.completions) == 1 and r.completions[0].cost == 5
    st = r.completions[0].steps
    assert (st[0].item, st[0].deficits, st[0].spend, st[0].left) == (None, (("str", 100),), 0, 5)
    assert (st[1].deficits, st[1].spend, st[1].left) == ((("str", 80),), 1, 4)
    assert st[-1].deficits == ()


@pytest.mark.parametrize("need,status", [(130, "solved"), (131, "infeasible")])
def test_spirit_130_vs_131(need, status):
    p = Problem(items=[Item("d", "amulet", 1, spirit=100)], loadouts=[Loadout("L", spirit=need)], base={"spirit": 30})
    assert solve(p).status == status


def dawn_problem(extra):
    return Problem(items=[Item("dawn", "amulet", 1, spirit=100)] + extra, loadouts=[Loadout("L", spirit=100)])


def test_remove_dawn_revalidate():
    no_dawn = lambda p, c: "dawn" not in c.items
    p = dawn_problem([Item("moon", "amulet", 5, spirit=100)])
    assert summary(solve(p)) == ("solved", [(1, "-", {"dawn"})])
    assert summary(solve(p, revalidate=no_dawn)) == ("solved", [(5, "-", {"moon"})])
    assert solve(dawn_problem([]), revalidate=no_dawn).status == "infeasible"


def test_circular_self_equip_rejected():
    p = Problem(items=[Item("loop", "ring", 1, requires={"str": 5}, attrs={"str": 5})], loadouts=[Loadout("L", {"str": 5})])
    assert solve(p).status == "infeasible"


def test_requirement_chain_must_not_be_final_state_only():
    r = solve(synergy())
    assert all(c.items != ("y",) for c in r.completions)
    assert solve(Problem(items=[Item("y", "a", 3, requires={"dex": 10}, grants=("blast",))],
                         loadouts=[Loadout("L", grants=("blast",))])).status == "infeasible"


def test_listing_not_used_twice():
    its = [Item("a", "ring1", 1, attrs={"str": 5}, listing="L"), Item("b", "ring2", 1, attrs={"str": 5}, listing="L")]
    assert solve(Problem(items=its, loadouts=[Loadout("l", {"str": 10})])).status == "infeasible"
    r = solve(Problem(items=its, loadouts=[Loadout("l", {"str": 10})], stock={"L": 2}))
    assert summary(r) == ("solved", [(2, "-", {"a", "b"})]) and dict(r.completions[0].stock_left) == {"L": 0}


def test_disabled_gem_does_not_grant():
    p = Problem(items=[Item("off", "a", 1, grants=(Grant("blast", False),))], loadouts=[Loadout("L", grants=("blast",))])
    assert solve(p).status == "infeasible"
    p2 = Problem(items=p.items + (Item("on", "a", 9, grants=("blast",)),), loadouts=p.loadouts)
    assert summary(solve(p2)) == ("solved", [(9, "-", {"on"})])


def test_inactive_weapon_stats_do_not_count():
    bow = Item("bow", "w2", 1, attrs={"str": 10}, weapon=True)
    only_a = Problem(items=[bow], loadouts=[Loadout("L", {"str": 10})], weaponsets=[WeaponSet("A", ("w1",))])
    assert solve(only_a).status == "infeasible"
    both = Problem(items=[bow], loadouts=only_a.loadouts, weaponsets=[WeaponSet("A", ("w1",)), WeaponSet("B", ("w1", "w2"))])
    r = solve(both)
    assert [(c.weapon_set, c.items) for c in r.completions] == [("B", ("bow",))]


def chain(n=5):
    """Item j needs c(j-1) and gives c(j). Slots sort so the search tries the last link first."""
    its = [Item(f"i{j}", f"s{n + 1 - j}", 0, requires={f"c{j - 1}": 1} if j > 1 else {}, attrs={f"c{j}": 1})
           for j in range(1, n + 1)]
    return Problem(items=its, loadouts=[Loadout("L", {f"c{n}": 1})])


def test_ten_attempt_limit_is_unresolved_not_infeasible():
    p = chain()
    capped = solve(p, Limits(max_expansions=10))
    assert (capped.status, capped.hit, capped.completions) == ("unresolved", "expansions", ())
    assert capped.remaining >= 1
    full = solve(p)
    assert full.status == "solved" and full.expansions > 10
    assert full.completions[0].items == ("i1", "i2", "i3", "i4", "i5")
    assert any(not ok for _, _, ok in full.attempts)


def test_combo_limit_is_unresolved():
    r = solve(chain(), Limits(max_combos=1))
    assert (r.status, r.hit) == ("unresolved", "combos")


def test_one_expansion_cap_then_uncapped_recovery():
    p = synergy()
    capped = solve(p, Limits(max_expansions=1))
    assert (capped.status, capped.hit, capped.completions) == ("unresolved", "expansions", ())
    assert capped.remaining >= 1
    r = solve(p)
    assert r.status == "solved" and r.remaining == 0
    assert r.cost_pruned == 3  # higher-cost alternatives cannot tie
    c = r.completions[0]
    assert c.items == ("x", "y") and c.cost == 5
    assert [(s.item, s.deficits, s.spend, s.left) for s in c.steps] == [
        (None, (("grant:blast", 1),), 0, 2), ("x", (("grant:blast", 1),), 2, 1), ("y", (), 5, 0)]
    assert verify(p, c)


def test_verify_rejects_tampered_completion():
    p = synergy()
    c = solve(p).completions[0]
    from dataclasses import replace
    assert not verify(p, replace(c, items=("y", "x")))
    assert not verify(p, replace(c, cost=c.cost - 1))
