from fractions import Fraction
from itertools import permutations

import pytest

from pob2opt.chayula.chains import (MAX_TARGETS, ChainError, Ev, Target,
                                    alternatives, run)
from pob2opt.chayula.contact import Stack
from pob2opt.chayula.rules import ORDERS

F = Fraction
KW = dict(transfer=F(1, 2), radius=10, blast=0, blast_radius=0)


def tg(i, x, y, h=10):
    return Target(i, (x, y), F(h))


def st(tid, m, inst="s", at=0, exp=10**6):
    return Stack("owner", tid, at, exp, F(m), inst)


def kill(tid, t=1):
    return Ev(t, "damage", tid, F(10**6))


def go(ts, ss, ev, order, **o):
    return run(ts, ss, ev, order, **{**KW, **o})


def deaths(r):
    return [e for e in r.ledger if e.kind == "death"]


def want(s, order, frac=F(1, 2), n=1):
    return F(s) * frac if n and order == "transfer_then_consume" else F(0)


@pytest.mark.parametrize("order", ORDERS)
def test_hundred_units_in_range(order):
    r = go([tg("A", 0, 0), tg("B", 5, 0, 1000)], [st("A", 100)], [kill("A")], order)
    (d,) = deaths(r)
    w = want(100, order)
    assert (d.target, d.other, d.stored, d.moved) == ("A", "B", 100, w)
    assert 0 <= w <= 100 and r.transferred == w
    assert dict(r.stored) == {"A": 0, "B": w}


@pytest.mark.parametrize("order", ORDERS)
def test_out_of_range_and_no_recipient(order):
    far = go([tg("A", 0, 0), tg("B", 11, 0, 1000)], [st("A", 100)], [kill("A")], order)
    (d,) = deaths(far)
    assert d.other == "" and d.moved == 0 and far.transferred == 0
    assert dict(far.stored) == {"A": 0, "B": 0}


@pytest.mark.parametrize("order", ORDERS)
@pytest.mark.parametrize("pos,inside", [((10, 0), True), ((6, 8), True),
                                        ((F(10) + F(1, 10**6), 0), False)])
def test_boundary_is_exact_and_inclusive(order, pos, inside):
    r = go([tg("A", 0, 0), tg("B", *pos, 1000)], [st("A", 100)], [kill("A")], order)
    assert (deaths(r)[0].other == "B") is inside
    assert ("range_boundary" in r.flags) is (pos != (F(10) + F(1, 10**6), 0) and inside)


@pytest.mark.parametrize("order", ORDERS)
def test_nearest_recipient_wins(order):
    ts = [tg("A", 0, 0), tg("B", 5, 0, 1000), tg("C", 3, 0, 1000)]
    assert deaths(go(ts, [st("A", 100)], [kill("A")], order))[0].other == "C"


@pytest.mark.parametrize("order", ORDERS)
def test_simultaneous_deaths_never_feed_each_other(order):
    ts = [tg("A", 0, 0), tg("B", 1, 0), tg("C", 5, 0, 1000)]
    r = go(ts, [st("A", 100), st("B", 40)], [kill("A"), kill("B")], order)
    ds = deaths(r)
    assert sorted((d.target, d.other, d.wave) for d in ds) == [("A", "C", 0), ("B", "C", 0)]
    total = want(100, order) + want(40, order)
    assert r.transferred == total == sum(d.moved for d in ds)
    assert dict(r.stored) == {"A": 0, "B": 0, "C": total}


@pytest.mark.parametrize("order", ORDERS)
def test_pop_before_death_leaves_nothing_to_transfer(order):
    r = go([tg("A", 0, 0), tg("B", 5, 0, 1000)], [st("A", 100)],
           [Ev(1, "pop", "A")], order)
    kinds = [e.kind for e in r.ledger]
    assert kinds.index("pop") < kinds.index("death")
    p, (d,) = next(e for e in r.ledger if e.kind == "pop"), deaths(r)
    assert (p.consumed, p.damage) == (100, 100)
    assert (d.stored, d.moved, r.transferred, dict(r.stored)["B"]) == (0, 0, 0, 0)


def chain(order, **o):
    ts = [tg("A", 0, 0), tg("B", 10, 0, 50), tg("C", 20, 0, 50)]
    return go(ts, [st("A", 100), st("B", 10)], [kill("A")], order,
              blast=F(1000), blast_radius=10, **o)


@pytest.mark.parametrize("order", ORDERS)
def test_two_waves_of_secondary_deaths(order):
    r = chain(order)
    assert [(d.target, d.wave) for d in deaths(r)] == [("A", 0), ("B", 1), ("C", 2)]
    assert r.dead == ("A", "B", "C") and not r.pending and r.failure is None
    blasts = [(e.wave, e.target, e.other) for e in r.ledger if e.kind == "blast"]
    assert blasts == [(0, "B", "A"), (1, "C", "B")]
    assert deaths(r)[1].stored >= 10
    assert all(v >= 0 for _, v in r.stored)


@pytest.mark.parametrize("order", ORDERS)
def test_wave_limit_reports_pending_not_resolved(order):
    r = chain(order, max_waves=2)
    assert r.failure == "wave_limit" and r.pending == ("C",)
    assert r.dead == ("A", "B") and len(deaths(r)) == 2


@pytest.mark.parametrize("order", ORDERS)
def test_isolated_boss_gets_no_on_kill_benefit(order):
    r = go([tg("A", 0, 0)], [st("A", 100)], [kill("A")], order,
           blast=F(1000), blast_radius=100)
    (d,) = deaths(r)
    assert d.other == "" and d.moved == 0 and r.transferred == 0
    assert not [e for e in r.ledger if e.kind == "blast"]


@pytest.mark.parametrize("order", ORDERS)
def test_dead_target_ignores_later_events_and_stacks(order):
    r = go([tg("A", 0, 0)], [st("A", 100), st("A", 7, "late", at=5)],
           [kill("A"), kill("A", 3), Ev(4, "pop", "A")], order)
    kinds = {e.kind for e in r.ledger}
    assert {"damage_dead", "pop_dead", "apply_dead"} <= kinds
    assert len(deaths(r)) == 1 and dict(r.health)["A"] == 10 - 10**6
    assert dict(r.stored)["A"] == 0


def test_target_order_does_not_change_results():
    base = [tg("A", 0, 0), tg("B", 0, 1), tg("C", 3, 0, 1000), tg("D", -3, 0, 1000)]
    for order in ORDERS:
        runs = {go(p, [st("A", 100), st("B", 30)], [kill("B"), kill("A")], order)
                for p in permutations(base)}
        assert len(runs) == 1
        (r,) = runs
        assert [d.other for d in deaths(r)] == ["C", "C"]
        assert "recipient_tie" in r.flags


@pytest.mark.parametrize("order", ORDERS)
def test_zero_transfer_moves_nothing(order):
    r = go([tg("A", 0, 0), tg("B", 5, 0, 1000)], [st("A", 100)], [kill("A")],
           order, transfer=0)
    assert r.transferred == 0 and dict(r.stored)["B"] == 0 and not r.stacks


def test_alternatives_flag_disagreement_consistently():
    ts = [tg("A", 0, 0), tg("B", 5, 0, 1000)]
    alt = alternatives(ts, [st("A", 100)], [kill("A")], **KW)
    assert set(alt.results) == set(ORDERS)
    assert "unresolved_consumption_order" in alt.flags
    assert alt.order_sensitive == ("order_sensitive" in alt.flags)
    quiet = alternatives(ts, [st("A", 100)], [Ev(1, "damage", "A", F(1))], **KW)
    assert not quiet.order_sensitive and "order_sensitive" not in quiet.flags


T1 = [tg("A", 0, 0)]
BAD = [
    lambda: run(T1, [], [], "nope", **KW),
    lambda: go(T1, [], [], ORDERS[0], transfer=F(3, 2)),
    lambda: go(T1, [], [], ORDERS[0], transfer=0.5),
    lambda: go(T1, [], [], ORDERS[0], radius=-1),
    lambda: go(T1, [], [], ORDERS[0], max_waves=0),
    lambda: go(T1 + T1, [], [], ORDERS[0]),
    lambda: go([tg(str(i), i, 0) for i in range(MAX_TARGETS + 1)], [], [], ORDERS[0]),
    lambda: go(T1, [Stack("other", "A", 0, 5, F(1), "i")], [], ORDERS[0]),
    lambda: go(T1, [st("A", 0)], [], ORDERS[0]),
    lambda: go(T1, [st("A", 1, at=5, exp=5)], [], ORDERS[0]),
    lambda: go(T1, [st("Z", 1)], [], ORDERS[0]),
    lambda: go(T1, [], [kill("Z")], ORDERS[0]),
    lambda: go(T1, [], [kill("A", 5)], ORDERS[0], until=2),
]


@pytest.mark.parametrize("call", BAD)
def test_invalid_input_rejected(call):
    with pytest.raises(ChainError):
        call()


@pytest.mark.parametrize("time,expected", [(999, 20), (1000, 0), (1001, 0)])
def test_transfer_keeps_original_expiry(time, expected):
    ts = [tg("A", 0, 0), tg("B", 2, 0, 1000)]
    r = go(ts, [st("A", 100, exp=1000)], [kill("A"), Ev(time, "pop", "B")],
           "transfer_then_consume", transfer="1/5")
    assert sum(e.consumed for e in r.ledger if e.kind == "pop") == expected
    assert sum(e.consumed for e in r.ledger if e.kind == "death") == 100
    assert [e.time for e in r.ledger] == sorted(e.time for e in r.ledger)


def test_lethal_projectile_feeds_both_orders():
    from pob2opt.chayula import contact
    from pob2opt.chayula.chains import from_hits

    params = contact.Params(((1, 100),), 1, 1000, mitigation="1/2")
    projectile = contact.Projectile(1, "skill", "source", "A", 17, 1, None, 20)
    hit = contact.resolve(params, [projectile], {(False, 1): (True, True)}, False)
    stacks, events = from_hits(hit, params, owner="source")
    assert events == (Ev(17, "damage", "A", 10),)
    outcomes = alternatives([tg("A", 0, 0), tg("B", 1, 0)], stacks, events,
                            transfer="1/5", radius=1, blast=0, blast_radius=0, owner="source")
    assert [outcomes.results[o].transferred for o in ORDERS] == [20, 0]
    assert all(r.diagnostic_only for r in outcomes.results.values())


def test_overlong_event_generator_stops_at_bound():
    from itertools import repeat
    with pytest.raises(ChainError):
        alternatives(T1, (), repeat(kill("A")), **KW)


def test_corrupt_transfer_cannot_create_extra_decay(monkeypatch):
    from pob2opt.chayula import chains
    monkeypatch.setattr(chains, "consumption_trace",
                        lambda *args: {"stored_final": 0, "per_survivor": 101})
    with pytest.raises(ChainError, match="inconsistent"):
        go([tg("A", 0, 0), tg("B", 1, 0)], [st("A", 100)], [kill("A")], ORDERS[0])
