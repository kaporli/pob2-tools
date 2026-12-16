"""Eclipse resource diagnostic: hand-computed traces, no engine."""

from __future__ import annotations

import math
from dataclasses import replace

import pytest

from pob2opt.combat.eclipse import (ACTIVATED, ALREADY_ACTIVE, CAST, DARKNESS,
                                    EXPIRED_DURATION, EXPIRED_EMPTY, EXPIRY, GLORY,
                                    INSUFFICIENT_DARKNESS, INSUFFICIENT_GLORY,
                                    EclipseParams, TraceEvent, simulate_eclipse)

S = 1_000_000


def params(**overrides) -> EclipseParams:
    base = EclipseParams(
        horizon_s=10.0, activation_glory=100.0, retention_sequence=(0.0, 40.0, 0.0),
        duration_s=4.0, darkness_drain_per_s=10.0, active_darkness_gain_factor=0.2,
        darkness_max=100.0, glory_max=200.0, glory_start=100.0)
    return replace(base, **overrides)


def cast(t_s: float) -> TraceEvent:
    return TraceEvent(int(t_s * S), CAST)


def outcomes(result, key):
    """(t_us, outcome) for rows whose kind or outcome equals ``key``."""
    return [(r.t_us, r.outcome) for r in result.trace if key in (r.kind, r.outcome)]


def test_expires_exactly_and_recasts_at_the_same_microsecond():
    r = simulate_eclipse(params(glory_start=200.0),
                         [cast(1), TraceEvent(5 * S, GLORY, 100.0), cast(5)])
    assert r.windows == ((1 * S, 5 * S), (5 * S, 9 * S))
    assert outcomes(r, EXPIRED_DURATION) == [(5 * S, EXPIRED_DURATION),
                                             (9 * S, EXPIRED_DURATION)]
    assert r.uptime_us == 8 * S
    assert r.longest_gap_us == 1 * S
    assert r.activations == 2


def test_window_still_open_at_horizon_is_clipped():
    r = simulate_eclipse(params(), [cast(8)])
    assert r.windows == ((8 * S, 10 * S),)
    assert r.uptime_us == 2 * S
    assert r.longest_gap_us == 8 * S
    assert not outcomes(r, EXPIRED_DURATION)


def test_no_cast_gives_full_gap():
    r = simulate_eclipse(params(), [TraceEvent(0, DARKNESS, 5.0)])
    assert r.uptime_us == 0 and r.uptime_fraction == 0.0
    assert r.longest_gap_us == 10 * S


def test_refusals_do_not_consume_retention():
    events = [cast(0), cast(1), TraceEvent(2 * S, GLORY, 59.0), cast(5),
              TraceEvent(6 * S, GLORY, 1.0), cast(6)]
    r = simulate_eclipse(params(retention_sequence=(40.0, 0.0)), events)
    assert outcomes(r, CAST) == [(0, ACTIVATED), (1 * S, ALREADY_ACTIVE),
                                 (5 * S, INSUFFICIENT_GLORY), (6 * S, ACTIVATED)]
    assert r.refusals == {ALREADY_ACTIVE: 1, INSUFFICIENT_GLORY: 1}
    glory_after_casts = [row.glory for row in r.trace if row.outcome == ACTIVATED]
    assert glory_after_casts == [40.0, 0.0]
    assert r.windows == ((0, 4 * S), (6 * S, 10 * S))


def test_darkness_gain_scaled_in_eclipse_and_saturates():
    events = [TraceEvent(0, DARKNESS, 50.0), cast(1), TraceEvent(2 * S, DARKNESS, 50.0),
              TraceEvent(6 * S, DARKNESS, 50.0), TraceEvent(7 * S, DARKNESS, 10.0)]
    r = simulate_eclipse(params(darkness_drain_per_s=0.0), events)
    gains = [(row.darkness, row.wasted) for row in r.trace if row.kind == DARKNESS]
    assert gains == [(50.0, 0.0), (60.0, 0.0), (100.0, 10.0), (100.0, 10.0)]
    assert r.darkness_wasted == 20.0


def test_drain_floors_at_zero_without_ending_eclipse():
    r = simulate_eclipse(params(darkness_start=30.0), [cast(0)])
    expiry = [row for row in r.trace if row.kind == EXPIRY]
    assert expiry[0].t_us == 4 * S and expiry[0].darkness == 0.0
    assert expiry[0].outcome == EXPIRED_DURATION
    assert r.windows == ((0, 4 * S),)


def test_empty_darkness_ends_eclipse_including_mid_window_gain():
    p = params(darkness_start=30.0, end_on_empty_darkness=True)
    r = simulate_eclipse(p, [cast(0)])
    assert r.windows == ((0, 3 * S),)
    assert outcomes(r, EXPIRED_EMPTY) == [(3 * S, EXPIRED_EMPTY)]
    # at 1 s: 20 left, +25 * 0.2 = 25, empty 2.5 s later
    r = simulate_eclipse(p, [cast(0), TraceEvent(1 * S, DARKNESS, 25.0)])
    assert r.windows == ((0, 3_500_000),)


def test_cast_at_zero_darkness_refused_when_eclipse_needs_darkness():
    r = simulate_eclipse(params(end_on_empty_darkness=True), [cast(0)])
    assert outcomes(r, CAST) == [(0, INSUFFICIENT_DARKNESS)]
    assert r.activations == 0


def test_input_order_does_not_change_result():
    events = [cast(1), TraceEvent(1 * S, GLORY, 100.0), TraceEvent(0, DARKNESS, 20.0)]
    p = params(glory_start=0.0)
    assert simulate_eclipse(p, events) == simulate_eclipse(p, list(reversed(events)))
    assert simulate_eclipse(p, events).activations == 1


def test_exhausted_retention_sequence_raises():
    with pytest.raises(ValueError, match="exhausted"):
        simulate_eclipse(params(glory_start=200.0, retention_sequence=()), [cast(0)])


@pytest.mark.parametrize("bad", [math.nan, math.inf, -1.0])
def test_non_finite_or_negative_inputs_rejected(bad):
    with pytest.raises(ValueError):
        params(duration_s=bad)
    with pytest.raises(ValueError):
        params(retention_sequence=(0.0, bad))
    with pytest.raises(ValueError):
        simulate_eclipse(params(), [TraceEvent(0, DARKNESS, bad)])


def test_event_time_and_kind_validated():
    for event in (TraceEvent(10 * S, CAST), TraceEvent(-1, CAST), TraceEvent(1.5, CAST),
                  TraceEvent(0, "mana", 1.0), TraceEvent(0, CAST, 1.0)):
        with pytest.raises(ValueError):
            simulate_eclipse(params(), [event])


def test_level13_grace_steps_and_fractional_expiry():
    from pob2opt.combat.eclipse import level_13

    p = level_13(horizon_s=8, retention=(40,), count_overflow=False)
    r = simulate_eclipse(p, [cast(0)])
    # 30 at t=3, 22 at t=4, 6 at t=5, depleted after another 6/24 s.
    assert r.windows == ((0, 5_250_000),)
    assert r.longest_gap_us == 2_750_000
    with pytest.raises(ValueError):
        level_13(horizon_s=8, retention=(100,), count_overflow=False)


def test_impale_cap_and_glory_generation():
    from pob2opt.combat.eclipse import IMPALE, level_13

    p = level_13(horizon_s=8, retention=(40,), count_overflow=False, darkness=2)
    events = [cast(0), TraceEvent(1, IMPALE, 45), TraceEvent(2, IMPALE, 15),
              TraceEvent(S, IMPALE, 5), TraceEvent(2*S, DARKNESS, 5)]
    r = simulate_eclipse(p, events)
    assert r.trace[2].darkness == 12
    assert r.trace[3].darkness == 13
    assert r.trace[4].glory == 52
    assert r.windows == ((0, 4_375_000),)


def test_overflow_is_explicit_and_retention_only_on_success():
    from pob2opt.combat.eclipse import level_13

    events = [cast(0), TraceEvent(S, DARKNESS, 5), cast(2)]
    p = level_13(horizon_s=3, retention=(40,), count_overflow=False)
    assert simulate_eclipse(p, events).trace[-1].glory == 40
    assert simulate_eclipse(replace(p, count_overflow=True), events).trace[-1].glory == 41
