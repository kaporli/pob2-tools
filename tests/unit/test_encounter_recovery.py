import pytest

from pob2opt.combat.encounter import Action, Actor, Target, simulate

SEC = 1_000_000


def run(actor, actions, limit=10 * SEC, hp=10**9):
    return simulate(actor, (Target("t", hp),), tuple(actions), limit)


def act(at, cost=0, skill="s", dur=1, dmg=1):
    return Action(at, skill, "t", dmg, dur, cost=cost)


def kinds(res, kind):
    return [r for r in res.trace if r.kind == kind]


@pytest.mark.parametrize("kw", [
    dict(mana=0, mana_reserved=1),
    dict(mana=0, mana_regen_per_s=1),
    dict(mana=0, mana_remainder=1),
    dict(mana=0, mana_max=-1),
    dict(mana=0, mana_max=10, mana_reserved=-1),
    dict(mana=0, mana_max=10, mana_reserved=11),
    dict(mana=0, mana_max=10, mana_regen_per_s=-1),
    dict(mana=0, mana_max=10, mana_remainder=-1),
    dict(mana=0, mana_max=10, mana_remainder=SEC),
    dict(mana=7, mana_max=10, mana_reserved=4),
    dict(mana=6, mana_max=10, mana_reserved=4, mana_remainder=1),
    dict(mana=11, mana_max=10),
    dict(mana=0, mana_max=10.0),
    dict(mana=0, mana_max=True),
    dict(mana=0, mana_max=10, mana_reserved=1.0),
    dict(mana=0, mana_max=10, mana_reserved=True),
    dict(mana=0, mana_max=10, mana_regen_per_s=1.5),
    dict(mana=0, mana_max=10, mana_regen_per_s=True),
    dict(mana=0, mana_max=10, mana_remainder=0.0),
    dict(mana=0, mana_max=10, mana_remainder=True),
])
def test_invalid_config(kw):
    with pytest.raises(ValueError):
        run(Actor(**kw), [])


def test_boundary_configs_accepted():
    res = run(Actor(mana=6, mana_max=10, mana_reserved=4), [])
    assert (res.actor.mana, res.actor.mana_remainder) == (6, 0)
    run(Actor(mana=5, mana_max=10, mana_reserved=4, mana_remainder=999_999), [])
    run(Actor(mana=0, mana_max=0, mana_reserved=0), [])


def test_exact_linear_recovery_and_spend():
    a = Actor(mana=0, mana_max=100, mana_regen_per_s=10, mana_remainder=500_000)
    res = run(a, [act(SEC, cost=10)], limit=2 * SEC)
    cast = kinds(res, "cast")[0]
    assert cast.mana_spent == 10
    assert (res.actor.mana, res.actor.mana_remainder) == (10, 500_000)
    assert res.actor.mana_max == 100 and res.actor.mana_regen_per_s == 10


def test_cost_boundary_exact_microsecond():
    a = Actor(mana=0, mana_max=10, mana_regen_per_s=1)
    assert kinds(run(a, [act(SEC - 1, cost=1)]), "skip")
    res = run(a, [act(SEC, cost=1)])
    assert kinds(res, "cast") and not kinds(res, "skip")


def test_simultaneous_decisions_spend_once():
    a = Actor(mana=10, mana_max=10)
    res = run(a, [act(5, cost=6, skill="a"), act(5, cost=6, skill="b")])
    assert len(kinds(res, "cast")) == 1 and len(kinds(res, "skip")) == 1
    assert sum(r.mana_spent for r in res.trace) == 6
    assert res.actor.mana == 4


def test_skip_never_spends_then_later_eligible():
    a = Actor(mana=0, mana_max=10, mana_regen_per_s=1)
    res = run(a, [act(SEC, cost=5), act(5 * SEC, cost=5)], limit=5 * SEC + 1)
    skip, cast = kinds(res, "skip")[0], kinds(res, "cast")[0]
    assert skip.mana_spent == 0 and cast.mana_spent == 5
    assert (res.actor.mana, res.actor.mana_remainder) == (0, 1)


def test_overcap_lost_with_reserved():
    a = Actor(mana=5, mana_max=10, mana_reserved=4, mana_regen_per_s=1)
    res = run(a, [act(10 * SEC, cost=6)], limit=12 * SEC)
    assert kinds(res, "cast")[0].mana_spent == 6
    assert (res.actor.mana, res.actor.mana_remainder) == (2, 0)
    capped = run(a, [], limit=20 * SEC)
    assert (capped.actor.mana, capped.actor.mana_remainder) == (6, 0)


def test_reserved_limits_spendable():
    a = Actor(mana=6, mana_max=10, mana_reserved=4)
    assert kinds(run(a, [act(0, cost=7)]), "skip")
    assert kinds(run(a, [act(0, cost=6)]), "cast")


def test_recovery_stops_at_death():
    a = Actor(mana=5, mana_max=100, mana_regen_per_s=2)
    res = simulate(a, (Target("t", 10),), (act(0, cost=1, dur=1000, dmg=100),), 10 * SEC)
    assert res.end_us == 1000
    assert (res.actor.mana, res.actor.mana_remainder) == (4, 2000)


def test_mana_spent_only_on_accepted_cast():
    a = Actor(mana=3, mana_max=10)
    res = run(a, [act(0, cost=3), act(10, cost=3)])
    spent = {r.kind: r.mana_spent for r in res.trace}
    assert spent["cast"] == 3 and spent["skip"] == 0 and spent["impact"] == 0
    assert Actor(mana=1).mana_max is None and Actor(mana=1).mana_remainder == 0
