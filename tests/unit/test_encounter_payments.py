import pytest

from pob2opt.combat.encounter import Action, Actor, Target, simulate

LIMIT = 10_000_000
S = 1_000_000  # one second in microseconds
U = 60_000_000  # drain units per mana point


def A(at, dur, skill="fire", **kw):
    return Action(at, skill, "t", 10, dur, **kw)


def sim(actions, mana=10, limit=LIMIT, **kw):
    kw.setdefault("mana_max", max(mana, 10))
    return simulate(Actor(mana, **kw), (Target("t", 1000),), actions, limit)


def casts(r):
    return [x.time_us for x in r.trace if x.kind == "cast"]


def test_rate_drains_gross_units_during_animation():
    # 60/min = 1 point/s, 2 s animation: 2 points = 120_000_000 units
    r = sim([A(0, 2 * S, mana_per_minute=60)])
    assert r.drained_units == 2 * U and r.actor.mana == 8


def test_upfront_cost_excluded_from_drained_units():
    r = sim([A(0, 2 * S, cost=3, mana_per_minute=60)])
    assert r.drained_units == 2 * U and r.actor.mana == 5


def test_two_casts_sum_and_back_to_back_at_ready_time():
    r = sim([A(0, S, mana_per_minute=60), A(S, S, mana_per_minute=120)])
    assert casts(r) == [0, S] and r.drained_units == 3 * U and r.actor.mana == 7


def test_partial_animation_integrates_to_simulation_end():
    r = sim([A(0, 2 * S, mana_per_minute=60)], limit=1_500_000)
    assert r.drained_units == 90_000_000
    assert (r.actor.mana, r.actor.mana_remainder, r.actor.mana_subunit) == (8, 500_000, 0)


def test_smallest_unit_and_subunit_borrow():
    # 1 us at 1/min = 1 unit: 5*U - 1 = 4 points, 999_999 millionths, 59 sixtieths
    r = sim([A(0, 1, mana_per_minute=1)], mana=5)
    assert r.drained_units == 1
    assert (r.actor.mana, r.actor.mana_remainder, r.actor.mana_subunit) == (4, 999_999, 59)


def test_subunit_preserved_without_activity():
    r = sim([], mana=5, mana_subunit=7)
    assert (r.actor.mana, r.actor.mana_subunit) == (5, 7)


@pytest.mark.parametrize("mana,cost,regen,ok", [
    (2, 0, 0, True),  # exactly sustainable
    (1, 0, 0, False),
    (4, 3, 0, False),  # upfront leaves 1, needs 2
    (1, 0, 1, True),  # regen 1/s offsets the 1/s drain
])
def test_animation_must_be_sustainable_after_upfront_and_regen(mana, cost, regen, ok):
    r = sim([A(0, 2 * S, cost=cost, mana_per_minute=60)], mana=mana, mana_regen_per_s=regen)
    assert bool(casts(r)) is ok
    assert r.drained_units == (2 * U if ok else 0)


def test_skipped_decision_costs_nothing():
    r = sim([A(0, S, mana_per_minute=60), A(S // 2, S, mana_per_minute=600)])
    assert casts(r) == [0] and r.drained_units == U


def test_regen_offsets_drain_in_final_mana():
    # -2 +2 over 2 s, balance stays 1
    r = sim([A(0, 2 * S, mana_per_minute=60)], mana=1, mana_regen_per_s=1, limit=2 * S)
    assert r.actor.mana == 1 and r.drained_units == 2 * U


def test_stored_uses_start_full_and_serial_recharge():
    acts = [A(t, 100_000, stored_uses=2, cooldown_us=S) for t in (0, 200_000, 400_000)]
    r = sim(acts, limit=500_000)
    assert casts(r) == [0, 200_000]
    assert r.actor.recharges == (("fire", (S, 2 * S)),)


def test_charge_ready_exactly_at_boundary_and_absolute_pending():
    # charge back at 1 s, cast at 1 s leaves completions at 2 s and 3 s
    acts = [A(t, 100_000, stored_uses=2, cooldown_us=S) for t in (0, 200_000, 400_000, S)]
    r = sim(acts, limit=1_500_000)
    assert casts(r) == [0, 200_000, S]
    assert r.actor.recharges == (("fire", (2 * S, 3 * S)),)


def test_recharge_starts_on_first_cast_not_at_zero():
    r = sim([A(5 * S, 100_000, stored_uses=2, cooldown_us=S)], limit=5_500_000)
    assert r.actor.recharges == (("fire", (6 * S,)),)


def test_single_use_unchanged():
    r = sim([A(0, 100_000, cooldown_us=S), A(S // 2, 100_000, cooldown_us=S)], limit=S // 2 + 1)
    assert casts(r) == [0] and r.actor.recharges == ()
    assert r.actor.cooldowns == (("fire", S),)


@pytest.mark.parametrize("actions,actor_kw", [
    ([A(0, 1, stored_uses=2)], {}),  # multi needs positive cooldown
    ([A(0, 1, stored_uses=0, cooldown_us=S)], {}),
    ([A(0, 1, stored_uses=2, cooldown_us=S), A(S, 1, stored_uses=3, cooldown_us=S)], {}),
    ([A(0, 1, stored_uses=2, cooldown_us=S), A(S, 1, stored_uses=2, cooldown_us=2 * S)], {}),
    ([A(0, 1, stored_uses=2, cooldown_us=S)], {"cooldowns": (("fire", 5),)}),
    ([A(0, 1, mana_per_minute=-1)], {}),
    ([], {"mana_subunit": 60}),
    ([], {"mana_subunit": -1}),
])
def test_invalid_inputs_raise(actions, actor_kw):
    with pytest.raises(ValueError):
        sim(actions, **actor_kw)


def test_regen_continues_after_drain_stops():
    r = sim([A(0, 2 * S, mana_per_minute=60)], mana=1, mana_regen_per_s=1)
    assert r.actor.mana == 9 and r.drained_units == 2 * U


def test_last_death_stops_another_actions_drain():
    r = simulate(Actor(10), [Target("t", 10)],
                 [A(0, S, delay_us=S), A(S, 4 * S, mana_per_minute=60)], 10 * S)
    assert (r.end_us, r.actor.mana, r.drained_units) == (2 * S, 9, U)


def test_fractional_result_carries_a_valid_pool():
    targets = [Target("t", 100)]
    r = simulate(Actor(1), targets, [A(0, 1, mana_per_minute=1)], 2)
    assert r.actor.mana_max == 1
    assert simulate(r.actor, targets, [], 0).actor == r.actor


def test_initial_partial_recharge_and_failed_payment():
    r = sim([A(t, 1, cost=cost, stored_uses=2, cooldown_us=100)
             for t, cost in [(0, 20), (1, 1), (2, 1), (50, 1)]],
            recharges=(("fire", (50,)),), limit=60)
    assert casts(r) == [1, 50]
    assert r.actor.recharges == (("fire", (150, 250)),)
