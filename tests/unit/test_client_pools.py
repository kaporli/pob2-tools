"""Energy Shield bypass (#388): the client's shares per damage type and what they do to the hits a build survives."""
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path[:0] = [str(Path(__file__).resolve().parent)]
import client_constants_fixture as cc  # noqa: E402

from pob2opt.combat import client_pools as pools, incoming as inc  # noqa: E402


def got(*rows, refused=()):
    return SimpleNamespace(rows=[{"source": src, "stat": stat, "name": "text", "kind": "PERCENT", "value": v} for src, stat, v in rows],
                           refused=list(refused), partial=[])


def shares(*rows, conditions=(), **kw):
    return dict(pools.bypass(got(*rows, **kw), conditions)[0].get("bypass", ()))


def test_the_shares_of_the_client():
    assert shares(("a", pools.ALL, 5), ("b", pools.ALL, 10)) == {t: 15 for t in pools.TYPES}
    assert shares(("a", pools.CHAOS, 33)) == {"chaos": 33}
    assert shares(("a", pools.ALL, 80), ("b", pools.CHAOS, 33)) == {**{t: 80 for t in pools.TYPES}, "chaos": 100}
    assert shares(("a", pools.ALL, 5), ("b", pools.NEVER, 1)) == {}
    assert shares(("a", pools.LOW, 20)) == {} and shares(("a", pools.LOW, 20), conditions={pools.BELOW_HALF})["fire"] == 20


def test_rows_that_are_not_read_stay():
    g = got(("a", pools.LOW, 20), ("b", pools.ALL, 5))
    fields, applied = pools.bypass(g, ())
    assert [r["stat"] for r in g.rows] == [pools.LOW] and applied == [("b", "text", "PERCENT", 5)]
    soulless = (("n", pools.ALL, 10),)
    assert shares(*soulless, refused=[("n", pools.MANA_FROM_LIFE, "text")]) == {}  # its Mana regeneration is not read
    assert shares(*soulless, ("n", pools.MANA_FROM_LIFE, 360)) == {} and shares(*soulless)["cold"] == 10


def test_a_condition_on_a_row_has_to_hold():
    g = got(("a", pools.ALL, 5))
    g.rows[0]["requires"] = ("on Low Life",)
    assert pools.bypass(g, ()) == ({}, []) and len(g.rows) == 1
    assert dict(pools.bypass(g, {"on Low Life"})[0]["bypass"])["fire"] == 5 and not g.rows


def test_bypass_reaches_life_before_energy_shield_is_gone():
    # 100 fire with 25% bypass: 75 from Energy Shield, 25 from Life
    assert inc._reduce(500, 1000, {"fire": 100}, None, (("fire", 25),)) == (475, 925, 0)
    # chaos takes 2 Energy Shield per point: 75 costs 150
    assert inc._reduce(500, 1000, {"chaos": 100}, None, (("chaos", 25),)) == (475, 850, 0)
    # what Energy Shield cannot hold goes to Life with the bypass
    assert inc._reduce(500, 30, {"fire": 100}, None, (("fire", 25),)) == (430, 0, 0)
    mana = [10]
    assert inc._reduce(500, 1000, {"fire": 100}, mana, (("fire", 25),)) == (485, 925, 0) and mana == [0]


def test_the_hits_survived():
    hit = inc.Hit((("fire", 100.0),), 0, hit_rate=1.0)
    base = inc.Defences(500, 1000)
    run = lambda *b: inc.survival(inc.mitigated(base, bypass=b) if b else base, hit, 10, rules=cc.RULES).hits  # noqa: E731
    assert run() == pytest.approx(15)
    # 25 Life a hit until Energy Shield is gone after 1000 / 75 hits: the pools still hold 1500 in total
    assert run(("fire", 25)) == pytest.approx(15)
    assert run(("fire", 50)) == pytest.approx(10)  # Life is gone after 500 / 50, 500 Energy Shield is left
    assert run(("fire", 100)) == pytest.approx(5)
    with pytest.raises(ValueError):
        inc.max_hit(inc.mitigated(base, bypass=(("fire", 25),)), "fire", rules=cc.RULES)
