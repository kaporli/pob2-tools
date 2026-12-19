import pytest
from pob2opt.combat.encounter import Action, Actor, Target, simulate
from pob2opt.combat.events import EventLimitExceeded


def run(actions, hp=10_000, limit=1000, **kw):
    return simulate(Actor(mana=100), (Target("T", hp), Target("U", 10**9)), actions, limit, **kw)


def act(at, skill="A", target="T", **kw):
    d = dict(damage=0, duration_us=1, ticks=2, interval_us=10, tick_damage=5)
    d.update(kw)
    return Action(at_us=at, skill=skill, target=target, **d)


def ticks(res, target="T"):
    return [(r.time_us, r.skill, r.effective) for r in res.trace if r.kind == "tick" and r.target == target]


def test_default_stacks_uncapped_and_keeps_empty_effect_id():
    r = run([act(0, damage=1), act(5, damage=1)])  # impacts 1 and 6, ticks 11,21 and 16,26
    assert ticks(r) == [(11, "A", 5), (16, "A", 5), (21, "A", 5), (26, "A", 5)]
    assert r.effective == 2 + 20
    assert all(x.effect_id == "" for x in r.trace if x.kind in ("impact", "tick"))


def test_explicit_stack_across_skills_is_independent():
    r = run([act(0, effect_id="e"), act(5, "B", effect_id="e", effect_mode="stack")])
    assert ticks(r) == [(11, "A", 5), (16, "B", 5), (21, "A", 5), (26, "B", 5)]


def test_overwrite_replaces_owner_damage_count_and_delay_and_tags_records():
    r = run([act(0, ticks=3, effect_id="e", effect_mode="overwrite"),
             act(5, "B", ticks=2, tick_damage=7, effect_id="e", effect_mode="overwrite")])
    assert ticks(r) == [(16, "B", 7), (26, "B", 7)]  # B impact 6, A's 11/21/31 cancelled
    assert {x.effect_id for x in r.trace if x.kind in ("impact", "tick")} == {"e"}


def test_overwrite_cancels_tick_due_at_same_time():
    r = run([act(0, effect_id="e", effect_mode="overwrite"),
             act(10, "B", tick_damage=9, effect_id="e", effect_mode="overwrite")])
    assert ticks(r) == [(21, "B", 9), (31, "B", 9)]  # B impact 11 precedes A's tick 11


def test_refresh_keeps_owner_and_damage_and_resets_remaining():
    r = run([act(0, effect_id="e", effect_mode="refresh"),
             act(15, "B", ticks=3, tick_damage=9, effect_id="e", effect_mode="refresh")])
    assert ticks(r) == [(11, "A", 5), (21, "A", 5), (31, "A", 5), (41, "A", 5)]  # reset at 16 to 3: 21,31,41


def test_refresh_counts_tick_due_exactly_now():
    r = run([act(0, effect_id="e", effect_mode="refresh"),
             act(10, "B", ticks=3, effect_id="e", effect_mode="refresh")])  # impact 11, tick 11 pending
    assert ticks(r) == [(11, "A", 5), (21, "A", 5), (31, "A", 5)]


def test_refresh_after_exhaustion_transfers_ownership():
    r = run([act(0, ticks=1, effect_id="e", effect_mode="refresh"),
             act(20, "B", tick_damage=9, effect_id="e", effect_mode="refresh")])
    assert ticks(r) == [(11, "A", 5), (31, "B", 9), (41, "B", 9)]


def test_implicit_and_explicit_keys_do_not_collide_and_groups_scope_to_target():
    r = run([act(0, effect_mode="overwrite"),
             act(5, "B", effect_id="A", effect_mode="overwrite"),
             act(10, "C", target="U", effect_id="A", effect_mode="overwrite")])
    assert ticks(r) == [(11, "A", 5), (16, "B", 5), (21, "A", 5), (26, "B", 5)]
    assert ticks(r, "U") == [(21, "C", 5), (31, "C", 5)]  # C impact 11 on U


def test_no_hit_after_target_death():
    r = run([act(0, damage=1), act(5, damage=1)], hp=8)  # 8-1-1-5=1 at 11, dies at 16
    assert ticks(r) == [(11, "A", 5), (16, "A", 1)]
    assert r.effective == 8 and max(x.time_us for x in r.trace if x.target == "T") == 16


def test_overwrite_suppressed_tick_counts_against_budget():
    acts = [act(0, ticks=3, effect_id="e", effect_mode="overwrite"),
            act(10, "B", ticks=1, effect_id="e", effect_mode="overwrite")]
    run(acts, max_events=6)  # 2 decides, 2 impacts, suppressed tick at 11, tick at 21
    with pytest.raises(EventLimitExceeded):
        run(acts, max_events=5)


def test_ticks_are_scheduled_lazily():
    r = run([act(0, ticks=10**12)], max_events=10_000)
    assert len(ticks(r)) == 99  # 11, 21, ..., 991


def test_no_ticks_default_effect_still_valid():
    r = run([act(0, damage=3, ticks=0, interval_us=0)])
    assert [(x.kind, x.effective) for x in r.trace if x.kind == "impact"] == [("impact", 3)]


@pytest.mark.parametrize("actions", [
    [act(0, ticks=0, interval_us=0, effect_id="e")],
    [act(0, ticks=0, interval_us=0, effect_mode="refresh")],
    [act(0, effect_mode="Stack")],
    [act(0, effect_mode="bogus")],
    [act(0, effect_mode="overwrite"), act(5, effect_mode="stack")],
    [act(0, effect_mode="overwrite"), act(5000, effect_mode="stack")],
    [act(0, effect_id="e", effect_mode="overwrite"), act(5, "B", effect_id="e")],
    [act(0, effect_mode="refresh"), act(5, effect_mode="refresh", interval_us=20)],
])
def test_invalid_requests_rejected(actions):
    with pytest.raises(ValueError):
        run(actions)


def test_delayed_arrival_order_controls_ownership():
    r = run([act(0, "A", delay_us=10, effect_id="e", effect_mode="overwrite"),
             act(5, "B", effect_id="e", effect_mode="overwrite")])
    assert ticks(r) == [(21, "A", 5), (31, "A", 5)]


def test_overwrite_at_scoring_boundary_suppresses_prior_stream():
    end = 120_000_000
    r = run([act(end - 21, effect_mode="overwrite"),
             act(end - 11, effect_mode="overwrite", tick_damage=9)], limit=end)
    assert ticks(r) == [(end, "A", 9)]
    assert (r.scored, r.effective) == (0, 9)


def test_same_time_impact_order_and_target_death():
    r = run([act(0, delay_us=5, effect_id="e", effect_mode="overwrite"),
             act(5, "B", effect_id="e", effect_mode="overwrite", tick_damage=8)], hp=7)
    assert ticks(r) == [(16, "B", 7)]
    assert r.raw == 8
