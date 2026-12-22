"""The dps a build can pay for (#316): `combat.resource_pace` and `ClientScorer.score_mana`. Synthetic snapshots; hand-calculated numbers."""
import sys
from dataclasses import replace
from fractions import Fraction as F
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parents[2] / "scripts"), str(Path(__file__).resolve().parent)]
import test_client_score as TS  # noqa: E402

from pob2opt.combat import resource_pace as P  # noqa: E402
from pob2opt.evaluation import client_score as cs  # noqa: E402


# ---------------------------------------------------------------- the share

def test_share_by_hand():
    # 100 Mana, 10 per use, 2 uses per second, 4 back per second, 20 s: 180 can be spent of the 400 a full rate asks
    assert P.share(P.Resource(100, 10, passive=4), 2, 20) == pytest.approx(180 / 400)
    assert P.share(P.Resource(100, 10, passive=20), 2, 20) == 1.0  # recovery pays for all of it
    assert P.share(P.Resource(100, 0), 2, 20) == 1.0  # no cost
    assert P.share(P.Resource(9, 10, passive=100), 2, 20) == 0.0  # 0xe08a30: the pool never holds one use
    assert P.share(P.Resource(9, 10), 2, 20, free=True) == 1.0
    assert P.share(P.Resource(100, 0, drain=20.0), 2, 20) == pytest.approx(100 / 400)
    # recovery that comes from the uses lowers the net cost of a use: 100 / ((20 - 5) x 20)
    assert P.share(P.Resource(100, 10, gained=5), 2, 20) == pytest.approx(100 / 300)
    assert P.seconds_to_empty(P.Resource(100, 10, passive=4), 2) == pytest.approx(100 / 16)
    assert P.seconds_to_empty(P.Resource(100, 10, passive=20), 2) is None


def uses(pool, cost, rate, passive, window):
    """Whole uses in the window: each as early as the use time and the pool allow."""
    t, mana, n, step = 0.0, pool, 0, 1 / rate
    while True:
        wait = max(0.0, (cost - mana) / passive) if mana < cost else 0.0
        t += wait
        if t >= window - 1e-9:
            return n
        mana = min(pool, mana + wait * passive) - cost
        n += 1
        t += step
        mana = min(pool, mana + step * passive)


@pytest.mark.parametrize("pool,cost,rate,passive,window", [(100, 10, 2, 4, 60), (500, 33, 1.7, 21, 120), (80, 7, 5, 3, 30), (40, 40, 1, 5, 90)])
def test_the_share_is_within_two_uses_of_a_simulation(pool, cost, rate, passive, window):
    got = P.share(P.Resource(pool, cost, passive=passive), rate, window) * rate * window
    assert abs(got - uses(pool, cost, rate, passive, window)) <= 2


def test_more_pool_or_recovery_never_lowers_the_share():
    last = 0
    for pool in range(0, 400, 7):
        now = P.share(P.Resource(pool, 10, passive=pool * 0.04), 2, 20)
        assert now >= last
        last = now
    assert last == 1.0


def test_inputs_are_checked():
    for bad in ((-1, 1), (float("nan"), 1), (10, -1), (True, 1)):
        with pytest.raises(ValueError):
            P.Resource(*bad)
    with pytest.raises(ValueError):
        P.share(P.Resource(10, 1), 0, 10)


# ---------------------------------------------------------------- the score

def scored(monkeypatch, mana=30, flags=(), stats=(), life=None, window=10.0, tags=None, **kw):
    """`score_mana` of the synthetic attack: 3 Mana per use, 2 uses per second. mana, life: the pools; stats: extra raw stats."""
    engine, costs = TS.attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD, **kw)
    real, rows = cs.defences, s.raw_stats

    def patched(*a, **k):
        out = {**real(*a, **k), "Mana": mana, "keystones": {"flags": list(flags), "immune": []}}
        return out if life is None else {**out, "Life": life}
    with monkeypatch.context() as m:
        m.setattr(cs, "defences", patched)
        m.setattr(s, "raw_stats", lambda b: rows(b) + [("passive:9", st, v) for st, v in stats])
        if tags:
            m.setattr(s.replay, "skill_tags", lambda k: tags)
        return s.score_mana(TS.build(nodes=(1,)), replace(TS.profile(), window_s=window))


def test_maximum_mana_changes_the_dps(monkeypatch):
    # 30 Mana recovers 30 x 4% = 1.2 per second; 42 of the 60 the full rate costs in 10 s: 70%
    got = scored(monkeypatch)
    assert got.status == "scored" and got.share == F(7, 10)
    assert got.dps == got.community.dps * F(7, 10) and got.rate == got.community.rate * F(7, 10)
    assert got.mana["cost_per_use"] == 3 and got.mana["cost_per_s"] == 6 and got.mana["recovery_per_s"] == 1.2
    assert got.mana["seconds_to_empty"] == pytest.approx(30 / 4.8)
    dps = [scored(monkeypatch, mana=m).dps for m in (0, 2, 3, 10, 20, 30, 40, 50, 200)]
    assert dps == sorted(dps) and dps[0] == dps[1] == 0 < dps[2] and dps[-1] == got.community.dps


def test_the_community_score_is_the_default_score(monkeypatch):
    got = scored(monkeypatch, mana=200)
    engine, costs = TS.attack_engine()
    assert got.rule == cs.RULE + "+mana-pace" and got.community.rule == cs.RULE
    assert got.as_dict()["community_digest"] == got.community.digest and got.digest


def test_cost_stats_change_the_dps(monkeypatch):
    base = scored(monkeypatch)
    # efficiency 50%: 3 x 100 / 150 = 2 per use, 42 of 40: all of it
    assert scored(monkeypatch, stats=[("base_mana_cost_efficiency_+%", 50)]).share == 1
    assert scored(monkeypatch, stats=[("base_mana_cost_-%", 40)]).share == 1  # 3 - trunc(1.2) = 2
    assert scored(monkeypatch, stats=[("attacks_do_not_cost_mana", 1)]).share == 1
    assert scored(monkeypatch, stats=[("no_mana_cost", 1)]).share == 1
    assert scored(monkeypatch, stats=[("melee_attacks_usable_without_mana_cost", 1)]).share == base.share  # a ranged attack
    assert ("passive:9", "base_mana_cost_-%", 40) in scored(monkeypatch, stats=[("base_mana_cost_-%", 40)]).consumed


def test_cost_paid_as_life_is_paced_by_life_and_taken_from_the_survival(monkeypatch):
    # all of the cost as Life: 3 per use, 6 per second. 31 Life: 30 can be spent, half of the 60
    got = scored(monkeypatch, stats=[(P.CONVERT, 100)], life=31)
    assert got.mana["cost_per_use"] == 0 and got.life["cost_per_use"] == 3 and got.share == F(1, 2)
    assert got.survival["life_spent_per_s"] == 3
    # with plenty of Life the dps is whole, the survival still pays: 6 Life per second for 10 s
    rich = scored(monkeypatch, stats=[(P.CONVERT, 100)], life=100_000)
    free = scored(monkeypatch, mana=200, life=100_000)
    assert rich.share == 1 and "life_spent_per_s" not in free.survival and rich.survival["survives"]
    half = scored(monkeypatch, stats=[(P.CONVERT, 50)], life=100_000)
    assert half.mana["cost_per_use"] == 1 and half.life["cost_per_use"] == 2  # trunc(50% of 3), and 1.5 rounded away from zero


def test_blood_magic_pays_life_and_mana_does_not_matter(monkeypatch):
    got = scored(monkeypatch, mana=0, flags=("no_mana",), life=1000)
    assert got.share == 1 and got.life["cost_per_use"] == 3


def test_a_refused_score_refuses(monkeypatch):
    engine, costs = TS.attack_engine()
    s = cs.ClientScorer(engine, costs, None, {"damage": "t"}, cs.THRESHOLD)
    got = s.score_mana(TS.build(items=()), TS.profile())
    assert got.status == "refused" and got.dps is None and "community score refused" in got.reasons


@pytest.mark.parametrize("stat", sorted(set(P.claims()) - {"base_maximum_mana", "maximum_mana_+%"}))
def test_every_claimed_stat_changes_the_dps_or_the_survival(monkeypatch, stat):
    seen = False
    for tags in (("Attack", "Melee"), ("Attack", "Movement"), ("Spell",), ("Spell", "Channel"), ("Attack", "Channel")):
        for base in ((), ((P.CONVERT, 50),)):
            for value in (60, -60):
                def go(*extra):
                    got = scored(monkeypatch, mana=30, life=31, stats=[*base, *extra], tags=tags)
                    return got.dps, got.survival["survives"], got.survival.get("life_spent_per_s")
                seen = seen or go() != go((stat, value))
    assert seen, stat
