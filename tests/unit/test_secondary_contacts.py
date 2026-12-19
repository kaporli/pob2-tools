import pytest

from pob2opt.combat.encounter import Action, Actor, Record, Secondary, Target, simulate
from pob2opt.combat.events import EventLimitExceeded

LIMIT = 10_000_000


def run(secondary=(), hps=(("a", 100), ("b", 100), ("c", 100)), damage=10, **kw):
    action = Action(0, "s", "a", damage, 1_000, secondary=tuple(secondary))
    return simulate(Actor(mana=100), tuple(Target(n, h) for n, h in hps), (action,), LIMIT, **kw)


def hits(result):
    return [r for r in result.trace if r.kind not in ("cast", "skip")]


def test_old_actions_keep_plain_records():
    r = run()
    assert [x.kind for x in r.trace] == ["cast", "impact"]
    assert r.trace[1] == Record(1_000, "impact", "s", "a", 10, 10)
    assert (r.trace[1].event_id, r.trace[1].parent_id, r.trace[1].owner) == (0, 0, "")


def test_simultaneous_order_and_parents():
    r = run([Secondary("on_hit", "c", 7), Secondary("contact", "b", 5), Secondary("contact", "b", 6)])
    h = hits(r)
    assert [(x.kind, x.target, x.raw) for x in h] == [
        ("impact", "a", 10), ("contact", "b", 5), ("contact", "b", 6),
        ("on_hit", "c", 7), ("on_hit", "c", 7), ("on_hit", "c", 7)]
    ids = [x.event_id for x in h]
    assert len(set(ids)) == len(ids) and all(ids)
    primary, c1, c2, e0, e1, e2 = h
    assert (c1.parent_id, c2.parent_id) == (primary.event_id, primary.event_id)
    assert (e0.parent_id, e1.parent_id, e2.parent_id) == (primary.event_id, c1.event_id, c2.event_id)
    assert all(x.owner == "s" for x in h[1:]) and primary.owner == ""


def test_delay_places_secondary_after_impact():
    r = run([Secondary("contact", "b", 5, 250)])
    assert [(x.time_us, x.kind) for x in hits(r)] == [(1_000, "impact"), (1_250, "contact")]


def test_on_kill_fires_only_on_kill():
    plan = [Secondary("on_kill", "b", 9)]
    killed = hits(run(plan, hps=(("a", 10), ("b", 100)), damage=10))
    assert [x.kind for x in killed] == ["impact", "on_kill"]
    assert killed[1].parent_id == killed[0].event_id and killed[1].target == "b"
    assert [x.kind for x in hits(run(plan, hps=(("a", 11), ("b", 100)), damage=10))] == ["impact"]


def test_contact_kill_triggers_on_kill():
    r = run([Secondary("contact", "b", 5), Secondary("on_kill", "c", 9)],
            hps=(("a", 100), ("b", 5), ("c", 100)))
    h = hits(r)
    assert [x.kind for x in h] == ["impact", "contact", "on_kill"]
    assert h[2].parent_id == h[1].event_id


def test_explosions_do_not_recurse():
    r = run([Secondary("on_hit", "b", 100), Secondary("on_kill", "c", 1)],
            hps=(("a", 100), ("b", 50), ("c", 100)))
    assert [x.kind for x in hits(r)] == ["impact", "on_hit"]


def test_no_double_count_and_dead_targets_blocked():
    r = run([Secondary("contact", "b", 5), Secondary("contact", "b", 5)],
            hps=(("a", 100), ("b", 1), ("c", 100)))
    h = hits(r)
    assert [x.kind for x in h] == ["impact", "contact"]
    assert r.raw == sum(x.raw for x in h) == 15
    assert r.effective == sum(x.effective for x in h) == 11
    assert r.scored == r.effective
    assert dict((t.name, t.hp) for t in r.targets) == {"a": 90, "b": 0, "c": 100}


def test_blocked_primary_schedules_nothing():
    first = Action(0, "k", "a", 100, 1_000)
    second = Action(5_000, "s", "a", 10, 1_000, secondary=(Secondary("contact", "b", 5),))
    r = simulate(Actor(mana=100), (Target("a", 100), Target("b", 100)), (first, second), LIMIT)
    assert all(x.kind != "contact" for x in r.trace)


def test_plan_is_bounded_by_event_budget():
    plan = [Secondary("contact", "b", 1)] * 5
    with pytest.raises(EventLimitExceeded):
        run(plan, max_events=5)
    explosions = [Secondary("contact", "b", 1), Secondary("on_hit", "b", 1)]
    with pytest.raises(EventLimitExceeded):
        run(explosions, max_events=3)
    with pytest.raises(EventLimitExceeded):
        run(explosions, max_events=4)
    run(explosions, max_events=5)


@pytest.mark.parametrize("bad", [
    [Secondary("burst", "b", 1)],
    [Secondary("contact", "zz", 1)],
    [Secondary("contact", "b", True)],
    [Secondary("contact", "b", -1)],
    [Secondary("contact", "b", 1, True)],
    [Secondary("contact", "b", 1, -1)],
    ["contact"],
])
def test_invalid_secondary_rejected(bad):
    with pytest.raises(ValueError):
        run(bad)


def test_non_tuple_plan_rejected():
    action = Action(0, "s", "a", 1, 1_000, secondary=[Secondary("contact", "b", 1)])
    with pytest.raises(ValueError):
        simulate(Actor(mana=1), (Target("a", 5), Target("b", 5)), (action,), LIMIT)
