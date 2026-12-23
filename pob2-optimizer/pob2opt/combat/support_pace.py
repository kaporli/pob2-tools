"""How often a player uses a skill whose support rewards or punishes a pace (#379): the pace that deals the most is taken.

Times in seconds. `gain` is the damage of a boosted use, `worth` that of a spectral hit, each against a plain one. See docs/specs/support-effects.md.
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


SLOT = Fraction(9, 10)  # each spectral projectile that fires makes the time to the next one this much shorter (client 0x23d40b0)


def spectral(period, duration, delay, most, worth):
    """(hits of a use, how much slower the uses are) of a skill that leaves a Spectral Projectile with each use. Client 0x1cf60f0, 0x23d3e40
    and 0x23d40b0: a use adds one and starts the wait of `duration` again. When the wait ends they fire one after the other: the time from
    the first to the second is `delay`, each later one `SLOT` times the one before. Above `most` the oldest is lost without firing. The
    player never pauses, or pauses after every n uses until all have fired."""
    period, duration, delay, worth = (Fraction(x) for x in (period, duration, delay, worth))
    if duration < 0 or delay < 0 or most < 0:
        raise ValueError("spectral projectiles: a time or a count below zero")
    best = 1 / period, Fraction(1), Fraction(1)
    for n in range(1, most + 1):
        cycle = (n - 1) * period + max(period, duration + delay * (1 - SLOT ** (n - 1)) / (1 - SLOT))
        value = n * (1 + worth) / cycle
        if value > best[0]:
            best = value, 1 + worth, n * period / cycle
    return best[1], best[2]
