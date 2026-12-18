import pytest
from dataclasses import FrozenInstanceError
from pob2opt.combat.encounter import Actor, Action, Target, simulate

S = 1_000_000


def A(**k):
    d = dict(at_us=0, skill="a", target="t", damage=10, duration_us=1000)
    d.update(k)
    return Action(**d)


def run(actions, actor=None, targets=None, limit=10_000, **k):
    return simulate(actor or Actor(mana=10), targets or (Target("t", 100),),
                    tuple(actions), limit, **k)


def kinds(r):
    return [(x.time_us, x.kind, x.skill) for x in r.trace]


def test_basic_cast_impact_and_resources():
    r = run([A(damage=30, delay_us=500, cost=4)])
    assert kinds(r) == [(0, "cast", "a"), (1500, "impact", "a")]
    assert (r.trace[1].raw, r.trace[1].effective) == (30, 30)
    assert r.actor.mana == 6 and r.targets[0].hp == 70
    assert (r.raw, r.effective, r.scored, r.end_us) == (30, 30, 30, 10_000)


def test_delay_does_not_block_actor():
    r = run([A(delay_us=5000), A(at_us=1000, skill="b")])
    assert kinds(r) == [(0, "cast", "a"), (1000, "cast", "b"),
                        (2000, "impact", "b"), (6000, "impact", "a")]


def test_busy_boundary_and_impact_before_decision():
    r = run([A(), A(at_us=999, skill="b"), A(at_us=1000, skill="c")])
    assert kinds(r) == [(0, "cast", "a"), (999, "skip", "b"), (1000, "impact", "a"),
                        (1000, "cast", "c"), (2000, "impact", "c")]


def test_initial_ready_us():
    r = run([A(at_us=499), A(at_us=500, skill="b")], Actor(mana=10, ready_us=500))
    assert kinds(r) == [(499, "skip", "a"), (500, "cast", "b"), (1500, "impact", "b")]


def test_cooldown_starts_at_cast_exclusive_expiry():
    r = run([A(cooldown_us=5000), A(at_us=4999), A(at_us=5000)])
    assert [k for k in kinds(r) if k[1] != "impact"] == [
        (0, "cast", "a"), (4999, "skip", "a"), (5000, "cast", "a")]


def test_initial_cooldown_blocks_only_until_expiry():
    r = run([A(at_us=2999), A(at_us=3000)], Actor(mana=10, cooldowns=(("a", 3000),)))
    assert [k for k in kinds(r) if k[1] != "impact"] == [(2999, "skip", "a"), (3000, "cast", "a")]


def test_mana_spend_and_refusal():
    r = run([A(cost=5), A(at_us=1000, skill="b", cost=1)], Actor(mana=5))
    assert [k for k in kinds(r) if k[1] != "impact"] == [(0, "cast", "a"), (1000, "skip", "b")]
    assert r.actor.mana == 0
    r = run([A(cost=6)], Actor(mana=5))
    assert kinds(r) == [(0, "skip", "a")] and r.actor.mana == 5 and r.raw == 0


@pytest.mark.parametrize("at,buff,kind", [(999, "b", "cast"), (1000, "b", "skip"), (0, "x", "skip")])
def test_required_buff_expiry_exclusive(at, buff, kind):
    r = run([A(at_us=at, required_buff=buff)], Actor(mana=10, buffs=(("b", 1000),)))
    assert r.trace[0].kind == kind


def test_same_time_decisions_follow_input_order():
    assert [k[1:] for k in kinds(run([A(skill="x"), A(skill="y")])) if k[1] != "impact"] == [("cast", "x"), ("skip", "y")]
    assert [k[1:] for k in kinds(run([A(skill="y"), A(skill="x")])) if k[1] != "impact"] == [("cast", "y"), ("skip", "x")]


def test_last_death_ends_instantly_and_overkill_is_clipped():
    r = run([A(damage=500), A(at_us=1000, skill="b")])
    assert kinds(r) == [(0, "cast", "a"), (1000, "impact", "a")]
    assert (r.raw, r.effective, r.end_us, r.targets[0].hp) == (500, 100, 1000, 0)


def test_dead_target_skipped_while_another_lives():
    ts = (Target("t", 10), Target("u", 100))
    r = run([A(), A(at_us=1000, skill="b"), A(at_us=1000, skill="c", target="u")], targets=ts)
    assert kinds(r) == [(0, "cast", "a"), (1000, "impact", "a"), (1000, "skip", "b"),
                        (1000, "cast", "c"), (2000, "impact", "c")]


def test_ticks_suppressed_after_death_and_clipped():
    ts = (Target("t", 25), Target("u", 1000))
    r = run([A(ticks=3, interval_us=100, tick_damage=20), A(at_us=1000, skill="b", target="u", damage=100)],
            targets=ts, limit=5000)
    ticks = [x for x in r.trace if x.kind == "tick"]
    assert [(x.time_us, x.raw, x.effective) for x in ticks] == [(1100, 20, 15)]
    assert (r.raw, r.effective, r.scored, r.end_us) == (130, 125, 125, 5000)
    assert [t.hp for t in r.targets] == [0, 900]


def test_ticks_after_impact_and_limit_inclusive():
    r = run([A(damage=1, ticks=3, interval_us=250, tick_damage=4)], limit=1500)
    assert [x.time_us for x in r.trace if x.kind == "tick"] == [1250, 1500]
    assert (r.raw, r.effective, r.scored) == (9, 9, 9)


def test_no_action_at_limit_but_impact_at_limit_counts():
    assert run([A(at_us=10_000)]).trace == ()
    r = run([A(at_us=9999, duration_us=1)])
    assert kinds(r) == [(9999, "cast", "a"), (10_000, "impact", "a")]
    assert (r.raw, r.effective, r.scored) == (10, 10, 10)


@pytest.mark.parametrize("dur,scored", [(120 * S - 1, 10), (120 * S, 0)])
def test_scored_window_is_strictly_before_120s(dur, scored):
    r = run([A(duration_us=dur)], limit=200 * S)
    assert (r.effective, r.scored) == (10, scored)


BAD = [dict(actions=[A(at_us=True)]), dict(actions=[A(at_us=1.0)]), dict(actions=[A(at_us=-1)]),
       dict(actions=[A(damage=1.5)]), dict(actions=[A(duration_us=0)]), dict(actions=[A(target="zz")]),
       dict(actions=[A(ticks=1, interval_us=0, tick_damage=1)]),
       dict(targets=(Target("t", 0),)), dict(targets=(Target("t", True),)),
       dict(targets=(Target("t", 5), Target("t", 6))), dict(limit=1.5), dict(limit=True)]


@pytest.mark.parametrize("bad", BAD)
def test_invalid_data_raises_value_error(bad):
    bad = bad.copy()
    with pytest.raises(ValueError):
        run(bad.pop("actions", [A()]), **bad)


def test_zero_ticks_with_zero_interval_is_valid():
    assert run([A(ticks=0, interval_us=0)]).raw == 10


def test_result_immutable_and_deterministic():
    actor = Actor(mana=10)
    r = run([A(cost=3)], actor)
    assert isinstance(r.trace, tuple) and actor.mana == 10
    with pytest.raises(FrozenInstanceError):
        r.raw = 1
    assert r == run([A(cost=3)], actor)


def test_event_bound_is_an_error_not_a_result():
    with pytest.raises(RuntimeError):
        run([A(ticks=100_000, interval_us=1, tick_damage=1)], targets=(Target("t", 10**9),),
            limit=10**9, max_events=10)


@pytest.mark.parametrize("expiry,expected", [(1000, 10), (1001, 17)])
def test_expiry_before_simultaneous_impact(expiry, expected):
    actor = Actor(1, buffs=(("boost", expiry),), summons=(("pet", 999),), weapon_set=2)
    result = simulate(actor, iter([Target("t", 20, (("slow", 1000),))]),
                      iter([A(impact_buff="boost", impact_bonus=7)]), 1000)
    assert result.scored == expected
    assert result.actor.summons == () and result.actor.weapon_set == 2
    assert result.targets == (Target("t", 20 - expected),)
    assert bool(result.actor.buffs) == (expiry > 1000)


def test_delayed_impact_preempts_tick_and_decision_at_final_death():
    result = run([A(ticks=2, interval_us=2000, tick_damage=30),
                  A(at_us=1000, delay_us=1000, damage=100),
                  A(at_us=3000)])
    assert kinds(result)[-1] == (3000, "impact", "a")
    assert (result.end_us, result.raw, result.effective, result.scored) == (3000, 110, 100, 100)


def test_unbounded_input_is_refused_before_queue_growth():
    from itertools import repeat
    from pob2opt.combat.events import EventLimitExceeded
    with pytest.raises(EventLimitExceeded):
        simulate(Actor(0), [Target("x", 1)], repeat(A(target="x")), 100, max_events=5)
