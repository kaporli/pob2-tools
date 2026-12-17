"""Synthetic tests for pob2opt.chayula.contact. Expected values are hand-computed."""
from fractions import Fraction as F

import pytest

from pob2opt.chayula import contact as C


def par(**k):
    k.setdefault("levels", ((1, 10), (2, 20)))
    k.setdefault("level", 1)
    k.setdefault("duration_ms", 1000)
    k.setdefault("rounding", "none")
    return C.Params(**k)


def pr(pid=1, t=0, src="A", acc=1, roll=0, d=5, hb=0, tgt="T"):
    r = None if roll is None else F(roll)
    return C.Projectile(pid, f"i{pid}", src, tgt, t, F(acc), r, F(d), F(hb))


def pop(t, src="A", tgt="T"):
    return C.Pop(t, "pop", src, tgt)


def geo(n=2, sure=True, poss=True):
    return {(s, i): (sure, poss) for s in (False, True) for i in range(1, n + 1)}


def run(p, projs, pops=(), g=None, sc="hi", sh=False):
    return C.resolve(p, projs, g or geo(len(projs) or 1), sh, pops, sc)


def kinds(r):
    return [s.kind for s in r.steps]


def test_miss_and_no_contact():
    r = run(par(), [pr(acc=F(1, 2), roll=F(3, 4))])
    assert (kinds(r), r.hits, r.direct, r.ledger, r.projectiles) == (["miss"], 0, 0, (), 1)
    for sc in ("lo", "hi"):
        r = run(par(), [pr()], g=geo(1, False, False), sc=sc)
        assert (kinds(r), r.hits) == (["no_contact"], 0)


def test_one_hit_trace():
    r = run(par(), [pr(t=7)])
    s, st = r.steps[0], r.ledger[0]
    assert (s.time, s.instance, s.source, s.owner, s.target) == (7, "i1", "A", "A", "T")
    assert (s.before, s.after, s.direct, r.hits, r.direct) == (0, 10, 5, 1, 5)
    assert (st.applied, st.expiry, st.magnitude, st.instance) == (7, 1007, 10, "i1")


def test_two_hits_give_twenty_once():
    r = run(par(), [pr(1, 0), pr(2, 100)], [pop(500), pop(600)])
    assert kinds(r) == ["hit", "hit", "pop", "pop_empty"]
    assert (r.steps[2].before, r.steps[2].after, r.steps[2].consumed) == (20, 0, 20)
    assert (r.consumed, r.hits, r.ledger) == (20, 2, ())


def test_expiry_boundary():
    r = run(par(), [pr()], [pop(999)])
    assert (kinds(r), r.consumed) == (["hit", "pop"], 10)
    r = run(par(), [pr()], [pop(1000)])
    e = r.steps[1]
    assert kinds(r) == ["hit", "expire", "pop_empty"] and r.consumed == 0
    assert (e.time, e.before, e.after, e.owner) == (1000, 10, 0, "A")


def test_hit_lands_before_pop_in_same_ms():
    r = run(par(), [pr(t=500)], [pop(500)])
    assert (kinds(r), r.consumed) == (["hit", "pop"], 10)


def test_zero_stack_pop():
    r = run(par(), [], [pop(5)], g={})
    s = r.steps[0]
    assert (s.kind, s.consumed, s.post_mitigation, r.projectiles) == ("pop_empty", 0, 0, 0)


def test_only_owner_consumes_own_stacks():
    r = run(par(), [pr(1, 0, "A"), pr(2, 0, "B")], [pop(10, "B"), pop(11, "C"), pop(12, "A", "U")])
    pops = [(s.kind, s.owner) for s in r.steps if s.kind.startswith("pop")]
    assert pops == [("pop", "B"), ("pop_empty", "C"), ("pop_empty", "A")]
    assert r.consumed == 10 and [s.owner for s in r.ledger] == ["A"]


def test_hit_bonus_needs_sourced_rule():
    r = run(par(), [pr(d=4, hb=F(1, 2))])
    assert (r.ledger[0].magnitude, r.direct) == (10, 6)
    from tests.unit.test_chayula_rules import doc
    with pytest.raises(C.ContactError):
        par(bonus_rule="tooltip:herald")
    evidence = doc()
    with pytest.raises(C.ContactError):
        par(bonus_rule=C.Register.load(evidence))
    evidence["rules"]["application"]["observations"][0]["value"] = {
        "hit_bonus_applies_to_decay": True}
    r = run(par(bonus_rule=C.Register.load(evidence)), [pr(d=4, hb=F(1, 2))])
    assert (r.ledger[0].magnitude, r.direct) == (15, 6)


@pytest.mark.parametrize("kw,exp", [
    ({}, 10), ({"level": 2}, 20), ({"increased": F(1, 2)}, 15), ({"curse": F(1, 5)}, 12),
    ({"wither": F(1, 10)}, 11),
    ({"increased": F(1, 2), "curse": F(1, 5), "wither": F(1, 10)}, F(99, 5))])
def test_each_input_varies_alone(kw, exp):
    assert run(par(**kw), [pr()]).ledger[0].magnitude == exp


@pytest.mark.parametrize("mode,step,kw,exp", [
    ("floor", 1, {"increased": F(1, 4)}, 12), ("ceil", 1, {"increased": F(1, 4)}, 13),
    ("half_up", 1, {"increased": F(1, 4)}, 13), ("none", 1, {"increased": F(1, 4)}, F(25, 2)),
    ("floor", 5, {"increased": F(1, 4)}, 10), ("ceil", 5, {"increased": F(1, 4)}, 15),
    ("half_up", 5, {"increased": F(1, 4)}, 15),
    ("floor", 5, {"increased": F(1, 2), "curse": F(1, 5), "wither": F(1, 10)}, 15),
    ("half_up", 5, {"increased": F(1, 2), "curse": F(1, 5), "wither": F(1, 10)}, 20)])
def test_declared_rounding(mode, step, kw, exp):
    assert run(par(rounding=mode, step=step, **kw), [pr()]).ledger[0].magnitude == exp


def test_round_once_per_stack_and_direct_unrounded():
    p = par(rounding="floor", increased=F(1, 4))
    r = run(p, [pr(1, 0, d=F(7, 3)), pr(2, 1, d=F(7, 3))], [pop(5)])
    assert (r.steps[2].before, r.consumed, r.direct) == (24, 24, F(14, 3))


def test_consume_ratio_and_mitigation_are_separate():
    r = run(par(consume_ratio=F(1, 2), mitigation=F(1, 4)), [pr(d=4)], [pop(5)])
    h, p = r.steps
    assert (h.direct, h.post_mitigation) == (4, 3)
    assert (p.before, p.after, p.consumed, p.post_mitigation) == (10, 0, 5, F(15, 4))
    assert (r.direct, r.consumed, r.post_mitigation) == (4, 5, F(27, 4))


def test_zero_magnitude_hit_stores_nothing():
    r = run(par(levels=((1, 0),)), [pr()])
    assert (r.hits, r.ledger) == (1, ())


G2 = {(False, 1): (True, True), (False, 2): (False, False),
      (True, 1): (True, True), (True, 2): (False, True)}


@pytest.mark.parametrize("sharp,lo,hi", [(False, 1, 1), (True, 1, 2)])
def test_sharpened_storm_brackets_two_projectiles(sharp, lo, hi):
    ps = [pr(1, acc=1, roll=None), pr(2, 1, acc=F(1, 2), roll=None)]
    b = C.bounds(par(), ps, G2, sharp)
    assert (b.lo.hits, b.hi.hits) == (lo, hi)
    assert b.lo.projectiles == b.hi.projectiles == 2 and b.hi.hits < 3
    assert (b.lo.direct, b.hi.direct) == (5 * lo, 5 * hi)
    assert (len(b.lo.ledger), len(b.hi.ledger)) == (lo, hi)


def test_projectiles_are_not_hits():
    g = {**geo(3, False, False), (False, 1): (True, True)}
    b = C.bounds(par(), [pr(1), pr(2), pr(3)], g, False)
    assert (b.lo.projectiles, b.lo.hits, b.hi.hits) == (3, 1, 1)


@pytest.mark.parametrize("sure,poss,acc,roll,lo,hi", [
    (True, True, 1, None, True, True), (True, True, F(1, 2), None, False, True),
    (True, True, 0, None, False, False), (False, True, 1, None, False, True),
    (False, True, 1, F(1, 2), False, True), (True, True, F(1, 2), F(1, 2), False, False),
    (True, True, F(1, 2), F(1, 4), True, True)])
def test_contact_and_accuracy_bounds(sure, poss, acc, roll, lo, hi):
    c = C.contacts([pr(acc=acc, roll=roll)], {(False, 1): (sure, poss)}, False)[0]
    assert (c.lo, c.hi) == (lo, hi)


@pytest.mark.parametrize("bad", [
    lambda: par(level=3), lambda: par(duration_ms=0), lambda: par(rounding="trunc"),
    lambda: par(increased=0.5), lambda: par(bonus_rule="nolink"), lambda: par(mitigation=2),
    lambda: par(step=0), lambda: pr(roll=1), lambda: pr(src=" "), lambda: pr(acc=2),
    lambda: pop(-1), lambda: C.contacts([pr(), pr()], geo(1), False),
    lambda: C.contacts([pr(2)], geo(1), False),
    lambda: C.contacts([pr()], {(False, 1): (True, False)}, False),
    lambda: C.contacts([pr()], geo(1), 1), lambda: run(par(), [pr()], sc="mid")])
def test_invalid_input_rejected(bad):
    with pytest.raises(C.ContactError):
        bad()
