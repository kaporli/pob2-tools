"""How often a player uses a skill whose support rewards or punishes a pace (#379): the pace that deals the most is taken.

Times in seconds. `gain` is the damage of a boosted use against a plain one. See docs/specs/support-effects.md.
"""
from fractions import Fraction


def boost(period, interval, gain):
    """(share of the uses that are boosted, how much slower the uses are) of a boost one use takes and the next can have `interval` later
    (client 0x20bc5d0: the use sets the timer). Uses are whole: the boost waits for the first use after the interval. The player keeps
    his pace or slows down until a use meets the interval."""
    period, interval = Fraction(period), Fraction(interval)
    if interval <= 0:
        return Fraction(1), Fraction(1)
    whole = interval / period
    best = None
    for k in {max(int(whole), 1), max(-int(-whole // 1), 1)}:
        every = max(period, interval / k)
        value = (k - 1 + gain) / (k * every)
        if best is None or value > best[0]:
            best = value, Fraction(1, k), period / every
    return best[1], best[2]
