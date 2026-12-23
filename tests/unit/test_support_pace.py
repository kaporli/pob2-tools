"""The pace of a skill with a boost for one use each interval (#379), against a plain simulation."""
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
