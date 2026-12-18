import pytest
from fractions import Fraction as F

from pob2opt.chayula.live_defense import Defense, replay


def E(t, raw, i="x"):
    return {"t": t, "id": i, "raw": raw}


def D(**kw):
    base = dict(shield=0, resistance=0, regen=F(0))
    base.update(kw)
    return Defense(**base)


def test_plain_hit_and_empty_trace():
    r = replay([E(0, 30)], 100, D())
    assert (r["life_end"], r["life_min"], r["hits"], r["death_ms"]) == (70, 70, 1, None)
    r = replay([], 100, D())
    assert (r["life_min"], r["life_end"], r["hits"], r["avoided"]) == (100, 100, 0, 0)


@pytest.mark.parametrize("res,dmg", [(50, 20), (0, 40), (100, 0), (-50, 60), (-100, 80)])
def test_resistance_including_negative(res, dmg):
    assert replay([E(0, 40)], 100, D(resistance=res))["life_end"] == 100 - dmg


def test_shield_absorbs_first_and_never_recharges():
    assert replay([E(0, 30)], 100, D(shield=50))["shield_end"] == 20
    r = replay([E(0, 80)], 100, D(shield=50))
    assert (r["shield_end"], r["life_end"]) == (0, 70)
    r = replay([E(0, 10), E(60000, 10)], 100, D(shield=15, regen=F(1)))
    assert (r["shield_end"], r["life_end"]) == (0, 95)


def test_shield_sees_mitigated_damage():
    r = replay([E(0, 20)], 100, D(shield=30, resistance=-100))
    assert (r["shield_end"], r["life_end"]) == (0, 90)


def test_regen_timing_and_cap():
    r = replay([E(0, 50), E(500, 10)], 100, D(regen=F(10)))
    assert (r["life_min"], r["life_end"]) == (45, 45)
    assert replay([E(0, 10), E(10000, 0)], 100, D(regen=F(10)))["life_end"] == 100
    assert replay([E(5000, 50)], 100, D(regen=F(10)))["life_end"] == 50


def test_unsorted_trace_is_ordered_by_time():
    r = replay([E(2000, 100), E(1000, 10)], 100, D())
    assert (r["death_ms"], r["hits"]) == (2000, 2)


def test_same_time_hits_keep_trace_order():
    d = D(avoid=50)
    assert replay([E(5, 10), E(5, 20)], 100, d)["life_end"] == 90
    assert replay([E(5, 20), E(5, 10)], 100, d)["life_end"] == 80


def test_death_stops_replay_and_zero_is_death():
    r = replay([E(0, 100), E(1, 5), E(2, 5)], 100, D())
    assert (r["death_ms"], r["hits"], r["life_end"]) == (0, 1, 0)
    r = replay([E(0, 60), E(1, 60), E(2, 60)], 100, D())
    assert (r["death_ms"], r["hits"], r["life_end"] <= 0) == (1, 2, True)


@pytest.mark.parametrize("avoid,phase,n,avoided", [
    (0, 0, 4, 0), (100, 0, 4, 4), (50, 0, 4, 2), (50, 50, 4, 2),
    (1, 99, 1, 1), (1, 0, 99, 0), (1, 0, 100, 1)])
def test_avoidance_extremes(avoid, phase, n, avoided):
    r = replay([E(i, 1) for i in range(n)], 1000, D(avoid=avoid), phase)
    assert (r["avoided"], r["hits"]) == (avoided, n)
    assert r["life_end"] == 1000 - (n - avoided)


def test_full_avoidance_takes_no_damage():
    r = replay([E(0, 10**6)], 100, D(avoid=100, shield=5))
    assert (r["life_end"], r["shield_end"], r["death_ms"]) == (100, 5, None)


@pytest.mark.parametrize("kw,exc", [
    ({"shield": -1}, ValueError), ({"shield": True}, TypeError),
    ({"shield": 1.5}, TypeError), ({"resistance": 101}, ValueError),
    ({"resistance": 1.0}, TypeError), ({"regen": 1}, ValueError),
    ({"regen": F(-1)}, ValueError), ({"avoid": 101}, ValueError),
    ({"avoid": -1}, ValueError), ({"avoid": False}, TypeError)])
def test_invalid_defense(kw, exc):
    with pytest.raises(exc):
        D(**kw)


@pytest.mark.parametrize("args,exc", [
    ({"life": 0}, ValueError), ({"life": -5}, ValueError),
    ({"life": 1.5}, TypeError), ({"life": True}, TypeError),
    ({"phase": 100}, ValueError), ({"phase": -1}, ValueError),
    ({"phase": "a"}, TypeError), ({"defense": object()}, TypeError)])
def test_invalid_replay_args(args, exc):
    kw = dict(trace=[E(0, 1)], life=100, defense=D(), phase=0)
    kw.update(args)
    with pytest.raises(exc):
        replay(**kw)


@pytest.mark.parametrize("ev,exc", [
    ({"t": 0, "id": "x"}, ValueError), ("nope", ValueError),
    (E(1.5, 1), TypeError), (E(0, 1.5), TypeError), (E(True, 1), TypeError),
    (E(-1, 1), ValueError), (E(0, -1), ValueError)])
def test_invalid_events(ev, exc):
    with pytest.raises(exc):
        replay([E(0, 1), ev], 100, D())


def test_gain_timing_limit_and_lethal_order():
    trace = [E(10, 70), E(20, 70)]
    assert replay(trace, 100, D(), gains=[(10, 80)])["life_end"] == 30
    assert replay(trace, 100, D(), gains=[(20, 80)])["death_ms"] == 20
    assert replay(trace, 100, D(), gains=[(5, 80)])["death_ms"] == 20
    with pytest.raises(ValueError):
        replay(trace, 100, D(), gains=[(10, -5)])
