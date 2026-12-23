"""The pace of a skill with a boost for one use each interval, or with Spectral Projectiles (#379), against a plain simulation."""
from fractions import Fraction as F

import pytest

from pob2opt.combat import support_pace as sp


def simulate_boost(period, interval, gain, wait, uses=2000):
    """Damage per second when the player waits up to `wait` for the boost, and otherwise uses the skill on time."""
    now, ready, dealt = F(0), F(0), F(0)
    for _ in range(uses):
        if now < ready <= now + wait:
            now = ready
        if now >= ready:
            dealt, ready = dealt + gain, now + interval
        else:
            dealt += 1
        now += period
    return dealt / now


@pytest.mark.parametrize("period", [F(1, 5), F(1, 2), F(7, 10), F(1), F(3)])
@pytest.mark.parametrize("interval", [F(1, 2), F(2), F(5)])
@pytest.mark.parametrize("gain", [F(13, 10), F(3), F(9)])
def test_the_boost_equals_the_best_simulated_pace(period, interval, gain):
    share, slower = sp.boost(period, interval, gain)
    got = slower * (1 - share + share * gain) / period
    best = max(simulate_boost(period, interval, gain, wait) for wait in (F(0), period * F(99, 100), interval))
    assert float(got) == pytest.approx(float(best), rel=5e-3)


def test_a_boost_without_an_interval_is_on_every_use():
    assert sp.boost(F(1, 2), 0, 2) == (1, 1)


def test_more_speed_and_a_shorter_interval_never_lower_the_boosted_damage():
    def dps(period, interval):
        share, slower = sp.boost(period, interval, F(5, 2))
        return slower * (1 - share + share * F(5, 2)) / period
    speeds = [dps(1 / F(n, 20), 2) for n in range(4, 200)]
    assert speeds == sorted(speeds)
    intervals = [dps(F(3, 10), F(n, 20)) for n in range(1, 200)]
    assert intervals == sorted(intervals, reverse=True)


def simulate_spectral(period, duration, delay, most, worth, burst, cycles=50):
    """`burst` uses (None: never a pause), then the player waits until every waiting projectile has fired."""
    now, dealt = F(0), F(0)
    for _ in range(cycles):
        waiting = 0
        for _ in range(burst or 20):
            dealt += 1
            waiting = min(waiting + 1, most)
            last, now = now, now + period
            if period > duration:  # the wait ends before the next use
                dealt, waiting = dealt + worth * waiting, 0
        if burst and waiting:
            fires = last + duration
            for k in range(waiting - 1):
                fires += delay * F(9, 10) ** k
            now, dealt = max(now, fires), dealt + worth * waiting
    return dealt / now


@pytest.mark.parametrize("period", [F(1, 10), F(1, 2), F(1), F(5)])
@pytest.mark.parametrize("worth", [F(1, 10), F(1), F(3)])
def test_spectral_projectiles_equal_the_best_simulated_burst(period, worth):
    more, slower = sp.spectral(period, F(2), F(1, 5), 6, worth)
    best = max(simulate_spectral(period, F(2), F(1, 5), 6, worth, n) for n in (None, *range(1, 15)))
    assert float(more * slower / period) == pytest.approx(float(best))


def test_more_speed_more_projectiles_and_less_delay_never_lower_the_spectral_damage():
    def dps(period=F(1, 2), duration=2, delay=F(1, 5), most=6):
        more, slower = sp.spectral(period, duration, delay, most, F(4, 5))
        return more * slower / period
    for values in ([dps(1 / F(n, 10)) for n in range(2, 100)], [dps(most=n) for n in range(12)],
                   [dps(delay=F(n, 20)) for n in range(40, -1, -1)], [dps(duration=F(n, 10)) for n in range(50, -1, -1)]):
        assert values == sorted(values)


def test_a_player_who_gains_nothing_from_a_pause_never_pauses():
    assert sp.spectral(F(1, 10), F(2), F(1, 5), 0, 1) == (1, 1)
    assert sp.spectral(F(1), F(50), F(1, 5), 1, F(1, 10)) == (1, 1)
    with pytest.raises(ValueError):
        sp.spectral(F(1), F(-1), F(0), 1, 1)
