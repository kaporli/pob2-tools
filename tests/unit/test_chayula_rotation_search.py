from dataclasses import replace
from itertools import product

import pytest

from pob2opt.chayula import rotations as r


def fixture(auto=False):
    return r.Kit((
        r.Spec("attack", 4, 400, reach=3, damage=10, duration=6000),
        r.Spec("pop", 5, 500, reach=3, per_stack=30, need=1),
        r.Spec("move", lock=250, step=3),
        r.Spec("wait", lock=250),
        r.Spec("curse", 3, 500, 3000, 3, duration=4000),
        r.Spec("buff", 2, 500, 8000, duration=4000),
        r.Spec("flask", lock=250, gain=20, uses=2)),
        60, regen=6, max_stacks=12, curse_pct=20, buff_pct=50, auto_curse=auto)


def benchmark(auto, moving, seed=11):
    kit = fixture(auto)
    def target(t):
        return 12 if moving and ((t + seed) // 3000) % 2 else 0
    events = r.simulate(kit, r.Policy(9), target)
    return events, [r.ledger(kit, events, target, end) for end in (5000, 120000)]


@pytest.mark.parametrize("auto,moving", list(product([True, False], repeat=2)))
def test_reproduction(auto, moving):
    events, windows = benchmark(auto, moving)
    assert (events, windows) == benchmark(auto, moving)
    assert all(a.t1 == b.t0 and a.mana1 == b.mana0 for a,b in zip(events, events[1:]))
    assert all(e.mana1 == e.mana0-e.cost+e.regen+e.restored-e.auto_cost >= 0 for e in events)
    for w in windows:
        assert bool(w["counts"]["move"]) == moving
        assert bool(w["counts"]["curse"]) != auto
        assert bool(w["triggered"]) == auto
    assert 0 < windows[-1]["uptime"]["buff"] < 120000


def test_independent_ladder_oracle():
    kit = fixture()
    kit = replace(kit, specs=tuple(a if a.name in ("attack", "pop") else replace(a, uses=0)
                                   for a in kit.specs))
    best = 0
    for sequence in product(("attack", "pop"), repeat=10):
        score = stacks = 0
        for action in sequence:
            if action == "attack":
                stacks += 1
                score += 10
            elif stacks:
                score += stacks * 30
                stacks = 0
            else:
                break
        else:
            best = max(best, score)
    assert best == 360
    assert r.optimum(kit, lambda t: 0, 10) == (best, ("attack",)*9 + ("pop",))


def test_boundary_and_corruption():
    k = fixture()
    target = lambda t: 0
    events = r.simulate(k, r.Policy(1, ()), target, 901)
    assert r.ledger(k, events, target, 400)["damage"]["attack"] == 0
    assert r.ledger(k, events, target, 401)["damage"]["attack"] == 10
    assert r.ledger(k, events, target, 900)["damage"]["pop"] == 0
    assert r.ledger(k, events, target, 901)["damage"]["pop"] == 30
    for bad in (replace(events[0], stacks=(6401,)), replace(events[0], mana1=60),
                replace(events[0], t1=401)):
        with pytest.raises(ValueError):
            r.ledger(k, (bad,)+events[1:], target, 901)


def test_wait_is_required_and_manual_vs_auto():
    kit = fixture()
    kit = replace(kit, mana0=0, regen=16, specs=tuple(
        a if a.name in ("attack", "wait") else replace(a, uses=0) for a in kit.specs))
    assert r.optimum(kit, lambda t: 0, 2) == (10, ("wait", "attack"))
    for moving, manual, automatic in (
        (False, (4931, 101450), (4512, 104500)),
        (True, (4819, 59200), (4624, 100000)),
    ):
        for auto, expected in ((False, manual), (True, automatic)):
            w = benchmark(auto, moving)[1][-1]
            assert (sum(w["damage"].values()), w["uptime"]["curse"]) == expected
